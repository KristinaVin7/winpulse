"""WinPulse Storage desktop UI; filesystem work stays in storage.py."""
import json
import os
import queue
import shutil
import subprocess
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import storage

VERSION = '0.3.0'


def human(n):
    sign = '-' if n < 0 else ''
    n = abs(n)
    for unit in ('B', 'KiB', 'MiB', 'GiB', 'TiB', 'PiB'):
        if n < 1024 or unit == 'PiB':
            return f'{sign}{n:.1f} {unit}'
        n /= 1024


def state_directory():
    return Path(os.environ.get('LOCALAPPDATA', str(Path.home() / '.local' / 'share'))) / 'WinPulse'


class StorageApp:
    """The preview's queue/worker and lazy tree retained, with persistent views."""
    def __init__(self, root):
        self.root = root
        self.ru = True
        self.dark = True
        self.data = self.current = None
        self.nodes = {}
        self.pending = queue.Queue()
        self.cancel = threading.Event()
        self.busy = False
        self.operation = None
        self.close_requested = False
        self.closed = False
        self.groups = []
        self.all_files = []
        self.cache_files = []
        self.app_rows = []
        self.more = {}
        self.filter_after = None
        self.delta = []
        self.errors = []
        self.elapsed = 0
        self.temp = Path(os.path.abspath(tempfile.gettempdir()))
        self.history = storage.History()
        self.path = tk.StringVar(value=str(Path.home()))
        self.mode = tk.StringVar(value='tree')
        self.search = tk.StringVar()
        self.status = tk.StringVar()
        self.selection_status = tk.StringVar()
        self.settings_path = state_directory() / 'settings.json'
        try:
            config = json.loads(self.settings_path.read_text(encoding='utf-8'))
            if not isinstance(config, dict): config = {}
            self.ru = config.get('language', 'ru') == 'ru'
            self.dark = config.get('theme', 'dark') == 'dark'
            saved_path = config.get('path')
            if isinstance(saved_path, str) and saved_path: self.path.set(saved_path)
        except (OSError, ValueError, TypeError):
            pass
        root.title(f'WinPulse Storage · {VERSION}')
        try: root.iconbitmap(str(Path(__file__).parent / 'assets' / 'icon.ico'))
        except tk.TclError: pass
        root.geometry('1240x840')
        root.minsize(1000, 760)
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.build()
        self.search.trace_add('write', self.schedule_filter)
        self.poll_after = root.after(100, self.poll)

    def t(self, en, ru):
        return ru if self.ru else en

    def build(self):
        for widget in self.root.winfo_children():
            widget.destroy()
        self.bg, self.panel, self.fg, self.muted, self.border = (
            ('#101820', '#192530', '#edf3f7', '#9cabb8', '#2b3c4b') if self.dark else
            ('#f2f5f8', '#ffffff', '#182c3d', '#607386', '#dce4ec'))
        self.accent = '#3dd6b0' if self.dark else '#087e70'
        self.root.configure(bg=self.bg)
        style = ttk.Style(self.root)
        style.theme_use('clam')
        style.configure('.', background=self.bg, foreground=self.fg, font=('Segoe UI', 10))
        style.configure('TFrame', background=self.bg)
        style.configure('TLabel', background=self.bg, foreground=self.fg)
        style.configure('Muted.TLabel', foreground=self.muted)
        style.configure('TButton', background=self.panel, foreground=self.fg, borderwidth=0, padding=(12, 8))
        style.map('TButton', background=[('active', self.border)], foreground=[('disabled', self.muted)])
        style.configure('Accent.TButton', background=self.accent, foreground='#102a28')
        style.map('Accent.TButton', background=[('active', '#61e1c2')])
        style.configure('TEntry', fieldbackground=self.panel, foreground=self.fg, insertcolor=self.fg, padding=8)
        style.configure('TCombobox', fieldbackground=self.panel, foreground=self.fg, padding=7)
        style.map('TCombobox', fieldbackground=[('readonly', self.panel)], foreground=[('readonly', self.fg)])
        style.configure('Treeview', background=self.panel, fieldbackground=self.panel,
                        foreground=self.fg, rowheight=31, borderwidth=0, font=('Segoe UI', 10))
        style.configure('Treeview.Heading', background=self.border, foreground=self.fg,
                        font=('Segoe UI', 10, 'bold'), padding=7, relief='flat')
        style.map('Treeview', background=[('selected', '#245b60')], foreground=[('selected', '#ffffff')])
        style.configure('Horizontal.TProgressbar', troughcolor=self.border, background=self.accent,
                        borderwidth=0, thickness=3)

        header = tk.Frame(self.root, bg=self.bg, padx=24, pady=17)
        header.pack(fill='x')
        tk.Label(header, text='◈', bg=self.bg, fg=self.accent, font=('Segoe UI', 27)).pack(side='left', padx=(0, 12))
        titles = tk.Frame(header, bg=self.bg); titles.pack(side='left')
        tk.Label(titles, text='WinPulse Storage', bg=self.bg, fg=self.fg, font=('Segoe UI', 21, 'bold')).pack(anchor='w')
        tk.Label(titles, text=self.t('Understand your space. Choose what stays.', 'Узнайте, что занимает место. Решайте, что оставить.'),
                 bg=self.bg, fg=self.muted, font=('Segoe UI', 10)).pack(anchor='w')
        ttk.Button(header, text='RU / EN', command=self.language).pack(side='right', padx=(8, 0))
        ttk.Button(header, text=self.t('Light theme', 'Светлая тема') if self.dark else self.t('Dark theme', 'Тёмная тема'),
                   command=self.theme).pack(side='right')

        bar = ttk.Frame(self.root, padding=(24, 0, 24, 12)); bar.pack(fill='x')
        ttk.Entry(bar, textvariable=self.path).pack(side='left', fill='x', expand=True)
        drives = [f'{letter}:\\' for letter in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ' if os.path.isdir(f'{letter}:\\')] if os.name == 'nt' else ['/']
        self.drive = ttk.Combobox(bar, values=drives, width=6, state='readonly')
        self.drive.pack(side='left', padx=8)
        self.drive.bind('<<ComboboxSelected>>', lambda _: self.path.set(self.drive.get()))
        ttk.Button(bar, text=self.t('Browse…', 'Обзор…'), command=self.choose).pack(side='left', padx=(0, 8))
        self.start_button = ttk.Button(bar, text=self.t('Scan', 'Сканировать'), style='Accent.TButton', command=self.start)
        self.start_button.pack(side='left')
        self.cancel_button = ttk.Button(bar, text=self.t('Cancel', 'Отмена'), command=self.cancel.set)
        self.cancel_button.pack(side='left', padx=(8, 0))

        cards = tk.Frame(self.root, bg=self.bg); cards.pack(fill='x', padx=24, pady=(0, 12))
        self.card_values = []
        for i, label in enumerate([self.t('SCANNED SIZE', 'ОБЪЁМ ДАННЫХ'), self.t('FILES', 'ФАЙЛЫ'),
                                   self.t('FREE ON DRIVE', 'СВОБОДНО НА ДИСКЕ'), self.t('CACHE CANDIDATES', 'КЭШИ И ВРЕМЕННЫЕ')]):
            card = tk.Frame(cards, bg=self.panel, padx=16, pady=10)
            card.grid(row=0, column=i, sticky='nsew', padx=(0 if i == 0 else 6, 0 if i == 3 else 6))
            cards.columnconfigure(i, weight=1)
            tk.Label(card, text=label, bg=self.panel, fg=self.muted, font=('Segoe UI', 9, 'bold')).pack(anchor='w')
            value = tk.Label(card, text='—', bg=self.panel, fg=self.fg, font=('Segoe UI', 22, 'bold'))
            value.pack(anchor='w'); self.card_values.append(value)

        workspace = ttk.Frame(self.root, padding=(24, 0, 24, 0)); workspace.pack(fill='both', expand=True)
        sidebar = tk.Frame(workspace, bg=self.panel, width=174, padx=10, pady=12)
        sidebar.pack(side='left', fill='y', padx=(0, 14)); sidebar.pack_propagate(False)
        self.nav_buttons = {}
        for key, en, ru in [('tree', 'Folder explorer', 'Дерево папок'), ('large', 'Largest files', 'Крупные файлы'),
                            ('duplicates', 'Duplicates', 'Дубликаты'), ('cache', 'Cleanup', 'Очистка'),
                            ('apps', 'App storage', 'Приложения'), ('history', 'Scan history', 'История'),
                            ('old', 'Older files', 'Старые файлы')]:
            button = tk.Button(sidebar, text=self.t(en, ru), command=lambda k=key: self.set_mode(k),
                               anchor='w', bg=self.panel, fg=self.fg, activebackground=self.border,
                               activeforeground=self.fg, relief='flat', bd=0, padx=12, pady=10,
                               font=('Segoe UI', 10), cursor='hand2')
            button.pack(fill='x', pady=2); self.nav_buttons[key] = button
        tk.Label(sidebar, text=self.t('LOCAL & PRIVATE\nNo cloud uploads\nNo administrator needed',
                                      'ДАННЫЕ ЛОКАЛЬНО\nБез отправки в облако\nБез прав администратора'),
                 bg=self.panel, fg=self.muted, justify='left', font=('Segoe UI', 9)).pack(side='bottom', anchor='w', padx=8, pady=10)

        body = ttk.Frame(workspace); body.pack(side='left', fill='both', expand=True)
        toolbar = ttk.Frame(body); toolbar.pack(fill='x', pady=(0, 8))
        self.view_title = ttk.Label(toolbar, font=('Segoe UI', 14, 'bold')); self.view_title.pack(side='left')
        self.find_button = ttk.Button(toolbar, text=self.t('Compare contents', 'Сравнить содержимое'), command=self.find_duplicates)
        self.find_button.pack(side='right')
        ttk.Entry(toolbar, textvariable=self.search, width=23).pack(side='right', padx=8)
        ttk.Label(toolbar, text=self.t('Filter', 'Фильтр'), style='Muted.TLabel').pack(side='right')
        breadcrumb = ttk.Frame(body); breadcrumb.pack(fill='x', pady=(0, 6))
        ttk.Button(breadcrumb, text='↑', width=3, command=self.up).pack(side='left')
        self.breadcrumb = ttk.Label(breadcrumb, style='Muted.TLabel'); self.breadcrumb.pack(side='left', padx=8)
        self.map = tk.Canvas(body, height=152, bg=self.panel, highlightthickness=0, cursor='hand2')
        self.map.pack(fill='x', pady=(0, 6)); self.map.bind('<Configure>', lambda _: self.draw_map())
        self.hint = ttk.Label(body, style='Muted.TLabel', wraplength=800); self.hint.pack(fill='x', pady=(0, 8))
        frame = ttk.Frame(body); frame.pack(fill='both', expand=True)
        self.tree = ttk.Treeview(frame, columns=('size', 'date'), selectmode='extended', height=5)
        self.tree.heading('#0', text=self.t('Name / location', 'Имя / расположение'))
        self.tree.heading('size', text=self.t('Size ↓', 'Размер ↓'), command=self.sort_size)
        self.tree.heading('date', text=self.t('Modified / details', 'Изменён / сведения'))
        self.tree.column('#0', width=450, minwidth=200)
        self.tree.column('size', width=115, stretch=False, anchor='e')
        self.tree.column('date', width=180, stretch=False)
        scroll = ttk.Scrollbar(frame, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set); scroll.pack(side='right', fill='y')
        horizontal = ttk.Scrollbar(frame, command=self.tree.xview, orient='horizontal')
        self.tree.configure(xscrollcommand=horizontal.set); horizontal.pack(side='bottom', fill='x')
        self.tree.pack(fill='both', expand=True)
        self.tree.bind('<<TreeviewOpen>>', self.expand)
        self.tree.bind('<<TreeviewSelect>>', lambda _: self.update_selection())
        self.tree.bind('<Double-1>', self.enter_selected)
        self.tree.bind('<Control-a>', self.select_all)
        self.tree.bind('<Control-c>', lambda _: self.copy())
        self.tree.bind('<BackSpace>', lambda _: self.up())

        footer = ttk.Frame(self.root, padding=(24, 10)); footer.pack(fill='x')
        ttk.Label(footer, textvariable=self.selection_status, style='Muted.TLabel').pack(side='left')
        self.preview_button = ttk.Button(footer, text=self.t('Review cleanup…', 'Предпросмотр очистки…'),
                                        style='Accent.TButton', command=self.review)
        self.preview_button.pack(side='right')
        ttk.Button(footer, text=self.t('Reveal', 'Проводник'), command=self.reveal).pack(side='right', padx=8)
        ttk.Button(footer, text=self.t('Copy path', 'Копировать путь'), command=self.copy).pack(side='right')
        self.progress = ttk.Progressbar(self.root, mode='indeterminate'); self.progress.pack(fill='x')
        ttk.Label(self.root, textvariable=self.status, style='Muted.TLabel', padding=(24, 7)).pack(fill='x')
        self.populate(); self.update_cards(); self.set_busy(self.busy)
        if not self.data: self.status.set(self.t('Choose a folder or drive to begin.', 'Выберите папку или диск для анализа.'))

    def save_settings(self):
        try:
            self.settings_path.parent.mkdir(parents=True, exist_ok=True)
            self.settings_path.write_text(json.dumps({'language': 'ru' if self.ru else 'en',
                'theme': 'dark' if self.dark else 'light', 'path': self.path.get()}, ensure_ascii=False), encoding='utf-8')
        except OSError:
            pass

    def schedule_filter(self, *_):
        if self.filter_after:
            self.root.after_cancel(self.filter_after)
        self.filter_after = self.root.after(250, self.populate)

    def language(self):
        if not self.busy:
            self.ru = not self.ru; self.build(); self.save_settings()

    def theme(self):
        if not self.busy:
            self.dark = not self.dark; self.build(); self.save_settings()

    def choose(self):
        if self.busy: return
        chosen = filedialog.askdirectory(initialdir=self.path.get() if Path(self.path.get()).is_dir() else None)
        if chosen: self.path.set(chosen)

    def set_busy(self, value):
        self.busy = value
        for button in (self.start_button, self.find_button, self.preview_button):
            button.state(['disabled'] if value else ['!disabled'])
        self.cancel_button.state(['!disabled'] if value else ['disabled'])
        if value: self.progress.start(12)
        else: self.progress.stop()

    def launch(self, kind, function):
        if self.busy: return
        self.operation = kind
        self.cancel.clear(); self.set_busy(True)
        def work():
            try: self.pending.put((kind, function()))
            except InterruptedError: self.pending.put(('cancelled', None))
            except Exception as exc: self.pending.put(('error', str(exc)))
        threading.Thread(target=work, daemon=kind != 'recycled').start()

    def start(self):
        if self.busy: return
        path = self.path.get()
        if not Path(path).is_dir():
            messagebox.showwarning('WinPulse', self.t('Choose an existing folder or drive.', 'Выберите существующую папку или диск.')); return
        self.status.set(self.t('Scanning… You can cancel at any time.', 'Сканирование… Можно отменить в любой момент.'))
        started = time.monotonic()
        def report(count, path):
            self.pending.put(('progress', (count, str(path))))
        def work():
            root, errors = storage.scan(path, self.cancel.is_set, limit=1_000_000, progress=report)
            all_files = list(storage.files(root))
            caches = [e for e in all_files if storage.candidate_kind(e, self.temp)]
            apps = storage.app_usage(root)
            return root, errors, time.monotonic() - started, all_files, caches, apps
        self.launch('ok', work); self.save_settings()

    def poll(self):
        if self.closed: return
        for _ in range(32):
            try: kind, value = self.pending.get_nowait()
            except queue.Empty: break
            if kind == 'progress':
                self.status.set(self.t('Scanning', 'Сканирование') + f': {value[0]:,}  ·  {value[1][-95:]}')
                continue
            self.set_busy(False)
            self.operation = None
            if kind == 'ok':
                self.data, self.errors, self.elapsed, self.all_files, self.cache_files, self.app_rows = value
                self.current = self.data; self.groups = []; self.mode.set('tree')
                try:
                    self.history.save(self.data)
                    self.delta = self.history.compare(str(self.data.path))
                except (OSError, ValueError) as exc:
                    self.delta = []; messagebox.showwarning('WinPulse', self.t('History unavailable: ', 'История недоступна: ') + str(exc))
                self.populate(); self.update_cards()
                self.status.set(f'{human(self.data.size)} · {self.elapsed:.2f} s · ' +
                    self.t('Skipped / inaccessible: ', 'Пропущено / недоступно: ') + str(len(self.errors)))
            elif kind == 'duplicates':
                self.groups = value; self.mode.set('duplicates'); self.populate()
                self.status.set(self.t('Content comparison complete. Groups: ', 'Сравнение содержимого завершено. Групп: ') + str(len(value)))
            elif kind == 'recycled':
                recycled, failed = value['recycled'], value['failed']
                if self.close_requested:
                    self.close(); return
                messagebox.showinfo('WinPulse', self.t('Moved to Recycle Bin: ', 'Перемещено в корзину: ') + str(len(recycled)) +
                                    self.t('\nFailed: ', '\nНе удалось: ') + str(len(failed)) +
                                    (self.t('\nRemaining files were not processed (cancelled).', '\nОставшиеся файлы не обработаны (отмена).') if value.get('cancelled') else '') +
                                    ('\n' + '\n'.join(str(x) for x in failed[:8]) if failed else ''))
                self.start()
            elif kind == 'cancelled':
                self.status.set(self.t('Cancelled. Previous results kept.', 'Отменено. Предыдущие результаты сохранены.'))
            else:
                self.status.set(self.t('Operation failed: ', 'Ошибка операции: ') + str(value))
                if self.close_requested:
                    self.close(); return
                messagebox.showwarning('WinPulse', str(value))
        self.poll_after = self.root.after(100, self.poll)

    def set_mode(self, mode):
        if self.busy: return
        self.mode.set(mode); self.populate()

    def add(self, node, parent='', full=False):
        label = str(node.path) if full else node.path.name or str(node.path)
        item = self.tree.insert(parent, 'end', text=('▸ ' if node.directory else '  ') + label,
                                values=(human(node.size), time.strftime('%Y-%m-%d %H:%M', time.localtime(node.modified))))
        self.nodes[item] = node
        if node.children: self.tree.insert(item, 'end', text='…')
        return item

    def expand(self, _):
        item = self.tree.focus(); node = self.nodes.get(item)
        if node and node.children:
            kids = self.tree.get_children(item)
            if len(kids) == 1 and kids[0] not in self.nodes:
                self.tree.delete(kids[0])
                self.add_batch(node.children, item)

    def add_batch(self, entries, parent='', offset=0):
        for node in entries[offset:offset + 400]: self.add(node, parent)
        if offset + 400 < len(entries):
            item = self.tree.insert(parent, 'end', text=self.t('Double-click to show more…', 'Двойной щелчок — показать ещё…'))
            self.more[item] = (entries, parent, offset + 400)

    def populate(self):
        if not hasattr(self, 'tree'): return
        self.filter_after = None
        self.tree.delete(*self.tree.get_children()); self.nodes.clear(); self.more.clear()
        mode = self.mode.get()
        labels = {'tree': ('Folder explorer', 'Дерево папок'), 'large': ('Largest files', 'Крупные файлы'),
                  'duplicates': ('Duplicates', 'Дубликаты'), 'cache': ('Cleanup', 'Очистка'),
                  'apps': ('App storage', 'Приложения'), 'history': ('Scan history', 'История сканирований'),
                  'old': ('Older files', 'Старые файлы')}
        self.view_title.configure(text=self.t(*labels[mode]))
        for key, button in self.nav_buttons.items():
            button.configure(bg=self.border if key == mode else self.panel, fg=self.accent if key == mode else self.fg)
        hints = {
            'tree': ('Double-click a folder or map tile to explore. Expand arrows to inspect nested files.', 'Двойной щелчок по папке или блок карты — переход внутрь. Стрелка раскрывает дерево.'),
            'large': ('Largest 2,000 files. Size alone does not mean a file is safe to remove.', 'Первые 2 000 крупных файлов. Большой размер не означает, что файл можно удалить.'),
            'cache': ('Known caches and old temporary files. Close the owning apps before cleanup; review each path.', 'Известные кэши и старые временные файлы. Закройте соответствующие приложения и проверьте пути.'),
            'old': ('Not modified for 180 days. These are your files, not automatically junk.', 'Не изменялись 180 дней. Это ваши файлы, они не считаются мусором автоматически.'),
            'duplicates': ('Compare contents to find SHA-256 matches. Keep at least one unchanged copy of every group.', 'Сравните содержимое по SHA-256. В каждой группе останется минимум одна неизменённая копия.'),
            'apps': ('Observed sizes within this scan, grouped by install location or application data folder. May be incomplete.', 'Измерено в пределах сканирования по папкам установки и данным приложений. Размеры могут быть неполными.'),
            'history': ('Saved locally across restarts. Changes below compare the two most recent scans of this location.', 'Сохраняется локально между запусками. Изменения — разница двух последних сканирований этой папки.')}
        self.hint.configure(text=self.t(*hints[mode]))
        query = self.search.get().strip().casefold()
        matches = lambda e: not query or query in str(e.path).casefold()
        if self.data:
            if mode == 'tree':
                self.add_batch([child for child in (self.current or self.data).children if matches(child)])
            elif mode in ('large', 'old', 'cache'):
                import heapq
                entries = (e for e in (self.cache_files if mode == 'cache' else self.all_files) if matches(e))
                if mode == 'old': entries = (e for e in entries if time.time() - e.modified > 180 * 86400)
                for entry in heapq.nlargest(2000, entries, key=lambda e: e.size): self.add(entry, full=True)
            elif mode == 'duplicates':
                for index, group in enumerate(self.groups, 1):
                    if query and not any(matches(e) for e in group): continue
                    parent = self.tree.insert('', 'end', text=f'{self.t("Group", "Группа")} {index}',
                                              values=(human(group[0].size * (len(group) - 1)), self.t('Potential savings', 'Можно освободить')), open=True)
                    for entry in group: self.add(entry, parent, True)
            elif mode == 'apps':
                for row in self.app_rows:
                    if query and query not in (row['name'] + str(row['path'])).casefold(): continue
                    source = self.t('Install folder' if row['source'] == 'install' else 'App data folder',
                                    'Папка установки' if row['source'] == 'install' else 'Данные приложения')
                    self.tree.insert('', 'end', text=f'{row["name"]}  ·  {row["path"]}', values=(human(row['size']), source))
            elif mode == 'history':
                try:
                    for record in self.history.list(str(self.data.path)):
                        self.tree.insert('', 'end', text=time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(record['time'])), values=(human(record['total']), self.t('Snapshot', 'Снимок')))
                    for path, delta in self.delta:
                        if delta and (not query or query in path.casefold()):
                            self.tree.insert('', 'end', text=path, values=(('+' if delta > 0 else '') + human(delta), self.t('Change', 'Изменение')))
                except (OSError, ValueError) as exc: self.status.set(str(exc))
        self.draw_map(); self.update_selection()

    def update_cards(self):
        if not self.data: return
        values = [human(self.data.size), f'{len(self.all_files):,}', '—', human(sum(e.size for e in self.cache_files))]
        try: values[2] = human(shutil.disk_usage(self.data.path).free)
        except OSError: pass
        for card, value in zip(self.card_values, values): card.configure(text=value)

    def draw_map(self):
        if not hasattr(self, 'map'): return
        self.map.delete('all')
        node = self.current or self.data
        self.breadcrumb.configure(text=str(node.path) if node else self.t('SPACE MAP', 'КАРТА ПРОСТРАНСТВА'))
        if not node or not node.size:
            self.map.create_text(24, 65, anchor='w', text=self.t('Your space, at a glance', 'Ваши данные — наглядно'),
                                 fill=self.muted, font=('Segoe UI', 14)); return
        width, height = max(1, self.map.winfo_width()), 152
        colors = ['#247b83', '#476cb2', '#7163a7', '#aa7444', '#367e67', '#a6536b', '#4d7893']
        # Slice-and-dice treemap: two bands, area proportional to logical size.
        children = [e for e in node.children if e.size > 0]
        if not children: return
        visible = children[:30]
        total = sum(e.size for e in visible)
        split = max(1, len(visible) // 2)
        rows = [visible[:split], visible[split:]] if len(visible) > 1 else [visible]
        y = 0
        for row in rows:
            if not row: continue
            row_size = sum(e.size for e in row)
            h = height * row_size / node.size
            x = 0
            for entry in row:
                w = width * entry.size / row_size
                tag = f'tile{len(self.map.find_all())}'
                color = colors[children.index(entry) % len(colors)]
                self.map.create_rectangle(x, y, x + w, y + h, fill=color, outline=self.panel, width=2, tags=tag)
                if w > 65 and h > 32:
                    self.map.create_text(x + 10, y + 9, anchor='nw', text=entry.path.name[:36] + '\n' + human(entry.size),
                                         fill='white', font=('Segoe UI', 9), width=max(1, w - 20), tags=tag)
                self.map.tag_bind(tag, '<Button-1>', lambda _, e=entry: self.navigate(e))
                x += w
            y += h
        if y < height - 2:
            self.map.create_rectangle(0, y, width, height, fill=self.border, outline=self.panel)
            if height - y > 22: self.map.create_text(10, y + 10, anchor='nw', fill=self.muted, text=self.t('Other files', 'Другие файлы'))

    def navigate(self, node):
        if self.busy: return
        if node.directory:
            self.current = node; self.mode.set('tree'); self.search.set(''); self.populate()
        else:
            for item, entry in self.nodes.items():
                if entry.path == node.path:
                    self.tree.selection_set(item); self.tree.see(item); break
            self.status.set(str(node.path))

    def up(self):
        if self.busy or not self.data or self.current is self.data: return
        target = self.current.path.parent
        stack = [self.data]
        while stack:
            node = stack.pop()
            if node.path == target: self.navigate(node); return
            stack.extend(child for child in node.children if child.directory)

    def enter_selected(self, event):
        item = self.tree.identify_row(event.y)
        if item in self.more:
            entries, parent, offset = self.more.pop(item)
            self.tree.delete(item); self.add_batch(entries, parent, offset); return 'break'
        node = self.nodes.get(item)
        if node and node.directory and self.tree.identify_region(event.x, event.y) == 'tree':
            self.navigate(node); return 'break'

    def selected_entries(self):
        return [self.nodes[i] for i in self.tree.selection() if i in self.nodes]

    def update_selection(self):
        entries = self.selected_entries()
        self.selection_status.set(f'{self.t("Selected", "Выбрано")}: {len(entries)} · {human(sum(e.size for e in entries))}')

    def select_all(self, _=None):
        self.tree.selection_set(list(self.nodes)); return 'break'

    def sort_size(self):
        for parent in ('', *self.tree.get_children()):
            rows = list(self.tree.get_children(parent))
            if rows and all(row in self.nodes for row in rows):
                for i, row in enumerate(sorted(rows, key=lambda x: self.nodes[x].size, reverse=True)):
                    self.tree.move(row, parent, i)

    def copy(self):
        entries = self.selected_entries()
        if entries:
            self.root.clipboard_clear(); self.root.clipboard_append('\n'.join(str(e.path) for e in entries))

    def reveal(self):
        entries = self.selected_entries()
        if not entries or os.name != 'nt': return
        node = entries[0]
        try:
            for parent in (node.path, *node.path.parents):
                if storage.linked(parent.lstat()): raise ValueError(self.t('Linked path refused.', 'Путь со ссылкой отклонён.'))
            subprocess.Popen([str(Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'explorer.exe'), '/select,', str(node.path)])
        except (OSError, ValueError) as exc: messagebox.showwarning('WinPulse', str(exc))

    def find_duplicates(self):
        if not self.data or self.busy: return
        self.status.set(self.t('Comparing file contents (SHA-256)…', 'Сравнение содержимого файлов (SHA-256)…'))
        self.launch('duplicates', lambda: storage.duplicates(self.data, self.cancel.is_set))

    def review(self):
        if self.busy: return
        entries = self.selected_entries()
        if not entries:
            messagebox.showinfo('WinPulse', self.t('Select files first. Ctrl / Shift selects multiple files.', 'Сначала выберите файлы. Ctrl / Shift — выбор нескольких файлов.')); return
        accepted, rejected = [], []
        for entry in entries:
            try:
                storage.validate_cleanup(entry, self.temp); accepted.append(entry)
            except (OSError, ValueError, RuntimeError) as exc:
                rejected.append(f'{entry.path}\n  {exc}')
        # Backend repeats the same guard immediately before every operation.
        try: storage.validate_duplicate_selection(accepted, self.groups)
        except (OSError, ValueError) as exc:
            messagebox.showwarning('WinPulse', str(exc)); return
        dialog = tk.Toplevel(self.root); dialog.title(self.t('Cleanup review', 'Предпросмотр очистки'))
        dialog.geometry('880x560'); dialog.minsize(650, 400); dialog.configure(bg=self.bg)
        dialog.transient(self.root); dialog.grab_set()
        ttk.Label(dialog, text=self.t('Review before moving to Recycle Bin', 'Проверьте перед перемещением в корзину'),
                  font=('Segoe UI', 16, 'bold'), padding=16).pack(anchor='w')
        ttk.Label(dialog, text=f'{len(accepted)} {self.t("files", "файлов")} · {human(sum(e.size for e in accepted))}\n' +
                  self.t('No permanent deletion. Restore using Windows Recycle Bin. Free space increases after emptying it.',
                         'Без безвозвратного удаления. Восстановление — через корзину Windows. Место освободится после её очистки.'),
                  wraplength=800, padding=(16, 0, 16, 10)).pack(anchor='w')
        text = tk.Text(dialog, bg=self.panel, fg=self.fg, relief='flat', wrap='word', font=('Segoe UI', 10), padx=12, pady=10)
        text.pack(fill='both', expand=True, padx=16)
        text.insert('end', '\n'.join(f'{human(e.size):>12}   {e.path}' for e in accepted))
        if rejected: text.insert('end', '\n\n' + self.t('BLOCKED / NOT SELECTED FOR CLEANUP\n', 'ЗАБЛОКИРОВАНО / НЕ БУДЕТ УДАЛЕНО\n') + '\n'.join(rejected))
        text.configure(state='disabled')
        actions = ttk.Frame(dialog, padding=16); actions.pack(fill='x')
        ttk.Button(actions, text=self.t('Cancel', 'Отмена'), command=dialog.destroy).pack(side='right')
        def confirm():
            dialog.destroy()
            self.status.set(self.t('Moving selected files to Recycle Bin…', 'Перемещение выбранных файлов в корзину…'))
            self.launch('recycled', lambda: storage.recycle_entries(accepted, self.temp, self.groups, self.cancel.is_set))
        button = ttk.Button(actions, text=self.t('Move to Recycle Bin', 'Переместить в корзину'), style='Accent.TButton', command=confirm)
        button.pack(side='right', padx=10)
        if not accepted: button.state(['disabled'])

    def close(self):
        if self.busy and self.operation == 'recycled':
            self.close_requested = True; self.cancel.set()
            self.status.set(self.t('Stopping cleanup safely; waiting for the current file…', 'Останавливаю очистку; ожидаю завершения операции с текущим файлом…'))
            return
        self.closed = True; self.cancel.set(); self.save_settings()
        for callback in (self.poll_after, self.filter_after):
            if callback:
                try: self.root.after_cancel(callback)
                except tk.TclError: pass
        self.root.destroy()


def main():
    import argparse
    parser = argparse.ArgumentParser(description='WinPulse Storage desktop disk explorer')
    parser.add_argument('--path', help='Initial folder or drive')
    parser.add_argument('--scan', action='store_true', help='Start scanning the initial folder')
    parser.add_argument('--self-test', metavar='REPORT', help='Run isolated desktop/package smoke checks and write a JSON report')
    args = parser.parse_args()
    if args.self_test:
        package_self_test(args.self_test)
        return
    root = tk.Tk()
    app = StorageApp(root)
    if args.path: app.path.set(args.path)
    if args.scan: root.after(100, app.start)
    root.mainloop()


def package_self_test(report_path):
    """Offline frozen-package check. Only creates and recycles its own fixture."""
    import traceback
    report = {'version': VERSION, 'checks': [], 'success': False}
    root = app = None
    previous_local = os.environ.get('LOCALAPPDATA')
    try:
        with tempfile.TemporaryDirectory(prefix='winpulse-selftest-') as directory:
            folder = Path(directory)
            os.environ['LOCALAPPDATA'] = str(folder / 'state')
            data = folder / 'data'; data.mkdir()
            for name in ('проверка.tmp', 'copy.tmp'):
                path = data / name; path.write_bytes(b'WinPulse isolated package fixture')
                stamp = time.time() - 9 * 86400; os.utime(path, (stamp, stamp))
            scanned, errors = storage.scan(data)
            assert not errors and scanned.size == 66
            report['checks'].append('scan_unicode')
            groups = storage.duplicates(scanned)
            assert len(groups) == 1
            report['checks'].append('duplicates_sha256')
            history = storage.History(folder / 'history')
            history.save(scanned); history.save(scanned)
            assert len(history.list(data)) == 2
            report['checks'].append('persistent_history')
            root = tk.Tk(); root.withdraw(); app = StorageApp(root)
            app.data = app.current = scanned
            app.all_files = list(storage.files(scanned)); app.cache_files = app.all_files
            app.groups = groups; app.history = history; app.temp = data
            for mode in ('tree', 'large', 'duplicates', 'cache', 'apps', 'history', 'old'):
                app.set_mode(mode)
            app.language(); app.theme(); root.update_idletasks()
            report['checks'].append('tk_views_ru_en_light_dark')
            result = storage.recycle_entries([groups[0][0]], data, groups)
            assert len(result['recycled']) == 1 and not result['failed'], result
            assert groups[0][1].path.is_file()
            report['checks'].append('windows_recycle_fixture_keeper_preserved')
            app.close(); root = app = None
            report['success'] = True
    except Exception:
        report['error'] = traceback.format_exc()
    finally:
        if app:
            app.close()
        elif root:
            root.destroy()
        if previous_local is None: os.environ.pop('LOCALAPPDATA', None)
        else: os.environ['LOCALAPPDATA'] = previous_local
        Path(report_path).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
