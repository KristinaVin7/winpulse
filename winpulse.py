"""Read-only system diagnostics and actionable resource-pressure hints."""
import argparse
import json
import os
import platform
import subprocess
import time
from datetime import datetime, timezone

import psutil


def assess(cpu, memory, disk, busy_disk=None, paging_mib_s=None):
    findings = []
    for value, threshold, metric, advice in (
        (cpu, 85, 'cpu', 'Inspect the CPU-heavy processes; repeat the sample under normal workload.'),
        (memory, 85, 'memory', 'Inspect memory-heavy processes and paging activity.'),
        (disk, 90, 'storage', 'Review free space; avoid deleting files without a backup.'),
        (busy_disk, 90, 'disk_busy', 'Check sustained disk activity and the processes generating I/O.'),
    ):
        if value is not None and value >= threshold:
            findings.append({'metric': metric, 'severity': 'warning', 'value_percent': round(value, 1), 'advice': advice})
    if paging_mib_s is not None and paging_mib_s >= 10 and memory >= 80:
        findings.append({'metric':'paging','severity':'warning','value_mib_s':round(paging_mib_s,2),'advice':'Memory pressure and paging may contribute to stalls; compare several samples.'})
    return findings


def disk_activity(before, after, elapsed):
    values=[]
    if elapsed <= 0: return values
    for key in before.keys() & after.keys():
        a=getattr(before[key],'busy_time',None); b=getattr(after[key],'busy_time',None)
        if a is not None and b is not None and b>=a:
            values.append(round(min(100,100*(b-a)/(elapsed*1000)),1))
    return sorted(values,reverse=True)


def windows_disk_activity():
    if platform.system() != 'Windows': return []
    script = r"$ErrorActionPreference='Stop'; $p=@(Get-CimInstance Win32_PerfFormattedData_PerfDisk_PhysicalDisk | Where-Object Name -ne '_Total' | ForEach-Object { [math]::Max(0,[math]::Min(100,100-[double]$_.PercentIdleTime)) }); ConvertTo-Json -InputObject $p -Compress"
    try:
        r=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',script],capture_output=True,text=True,timeout=8,check=True)
        values=json.loads(r.stdout)
        return sorted([float(x) for x in values if isinstance(x,(int,float)) and 0<=x<=100],reverse=True) if isinstance(values,list) else []
    except (OSError,ValueError,subprocess.SubprocessError): return []


def event_summary():
    if platform.system() != 'Windows':
        return {'status': 'unsupported'}
    script = r"""$ErrorActionPreference='Stop'; $out=@(); foreach($log in @('System','Application')) { try { $events=@(Get-WinEvent -FilterHashtable @{LogName=$log;Level=1,2;StartTime=(Get-Date).AddDays(-1)} -MaxEvents 500 -ErrorAction Stop); $groups=@($events | Group-Object Id | Sort-Object Count -Descending | Select-Object -First 10 | ForEach-Object { @{id=[int]$_.Name;count=$_.Count} }); $out+=@{log=$log;sample_count=$events.Count;groups=$groups;status='ok'} } catch { if($_.FullyQualifiedErrorId -like 'NoMatchingEventsFound*') {$out+=@{log=$log;sample_count=0;groups=@();status='ok'}} else {$out+=@{log=$log;status='unavailable'}} } }; ConvertTo-Json -InputObject @($out) -Depth 5 -Compress"""
    try:
        result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', script], capture_output=True, text=True, timeout=20, check=True)
        return {'status': 'ok', 'logs': json.loads(result.stdout)}
    except (OSError, subprocess.SubprocessError, ValueError):
        return {'status': 'unavailable'}


def startup_summary():
    if platform.system() != 'Windows':
        return {'status': 'unsupported'}
    import winreg
    counts = {}
    for label, hive in [('current_user', winreg.HKEY_CURRENT_USER), ('local_machine', winreg.HKEY_LOCAL_MACHINE)]:
        for name in ('Run','RunOnce'):
            try:
                with winreg.OpenKey(hive, r'Software\Microsoft\Windows\CurrentVersion'+'\\'+name) as key:
                    counts[label+'_'+name.lower()] = winreg.QueryInfoKey(key)[1]
            except FileNotFoundError: counts[label+'_'+name.lower()] = 0
            except OSError: counts[label+'_'+name.lower()] = None
    from pathlib import Path
    for label, env in [('user_startup_folder','APPDATA'),('common_startup_folder','ProgramData')]:
        root=os.environ.get(env)
        try:
            counts[label]=sum(p.is_file() and p.name.lower()!='desktop.ini' for p in (Path(root)/'Microsoft'/'Windows'/'Start Menu'/'Programs'/'Startup').iterdir()) if root else None
        except FileNotFoundError: counts[label]=0
        except OSError: counts[label]=None
    return {'status': 'partial' if None in counts.values() else 'ok', 'entry_counts': counts}


def collect(seconds=2.0, include_events=False, include_names=False):
    if not 0.2 <= seconds <= 30:
        raise ValueError('sample duration must be between 0.2 and 30 seconds')
    processes = []
    for p in psutil.process_iter(['pid']):
        try:
            p.cpu_percent(None)
            processes.append(p)
        except (psutil.Error, OSError):
            continue
    psutil.cpu_percent(None)
    before = psutil.disk_io_counters()
    per_before = psutil.disk_io_counters(perdisk=True) or {}
    swap_before = psutil.swap_memory()
    start = time.monotonic()
    time.sleep(seconds)
    elapsed = time.monotonic() - start
    cpu = psutil.cpu_percent(None)
    after = psutil.disk_io_counters()
    per_after = psutil.disk_io_counters(perdisk=True) or {}
    mem = psutil.virtual_memory()
    swap = psutil.swap_memory()
    rows = []
    for p in processes:
        try:
            row = {'pid': p.pid, 'cpu_percent': round(p.cpu_percent(None), 1), 'rss_mib': round(p.memory_info().rss / 1048576, 1)}
            if include_names:
                row['name'] = p.name()
            rows.append(row)
        except (psutil.Error, OSError):
            continue
    root = os.environ.get('SystemDrive', 'C:') + '\\' if platform.system() == 'Windows' else '/'
    disk = psutil.disk_usage(root)
    io = None
    if before and after:
        io = {'read_mib_s': round(max(0, after.read_bytes-before.read_bytes)/elapsed/1048576, 2), 'write_mib_s': round(max(0, after.write_bytes-before.write_bytes)/elapsed/1048576, 2)}
    busy=disk_activity(per_before,per_after,elapsed)
    activity_source='per_device_busy_time' if busy else 'unavailable'
    if not busy and platform.system()=='Windows':
        busy=windows_disk_activity()
        if busy: activity_source='windows_cim_idle_counter'
    # psutil documents Windows swap-in/out counters as always zero.
    paging=None if platform.system()=='Windows' else round(max(0,(swap.sin+swap.sout)-(swap_before.sin+swap_before.sout))/elapsed/1048576,2)
    return {'timestamp_utc': datetime.now(timezone.utc).isoformat(), 'os': platform.system(), 'sample_seconds': round(elapsed, 2), 'cpu_percent': cpu, 'memory_percent': mem.percent, 'available_memory_mib': round(mem.available/1048576), 'swap_percent': swap.percent, 'system_disk_percent': disk.percent, 'free_disk_gib': round(disk.free/1073741824, 2), 'disk_io': io, 'disk_activity_percent': busy, 'disk_activity_source': activity_source, 'paging_mib_s': paging, 'memory_total_mib': round(mem.total/1048576), 'top_cpu': sorted(rows, key=lambda x:x['cpu_percent'], reverse=True)[:5], 'top_memory': sorted(rows,key=lambda x:x['rss_mib'],reverse=True)[:5], 'startup': startup_summary(), 'events': event_summary() if include_events else {'status':'not_requested'}, 'findings': assess(cpu,mem.percent,disk.percent,max(busy,default=None),paging)}


def compare(samples):
    if not samples: raise ValueError('at least one sample required')
    metrics={}
    for key in ('cpu_percent','memory_percent','system_disk_percent','available_memory_mib','paging_mib_s'):
        values=[x[key] for x in samples if isinstance(x.get(key),(int,float))]
        if values: metrics[key]={'min':min(values),'max':max(values),'average':round(sum(values)/len(values),2),'change':round(values[-1]-values[0],2)}
    return {'sample_count':len(samples),'metrics':metrics,'note':'Changes over short samples do not establish memory leaks or root causes.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds', type=float, default=2)
    parser.add_argument('--samples', type=int, default=1, help='Repeat sample 1 to 10 times')
    parser.add_argument('--events', action='store_true', help='Read up to 500 recent critical/error events per Windows log, grouped by event ID')
    parser.add_argument('--process-names', action='store_true', help='Include process names; may reveal installed software')
    parser.add_argument('--output', help='Write a JSON report to a new file (never overwrite)')
    args = parser.parse_args()
    try:
        if not 1<=args.samples<=10: raise ValueError('samples must be between 1 and 10')
        samples=[collect(args.seconds,args.events and i==args.samples-1,args.process_names) for i in range(args.samples)]
        result=samples[0] if args.samples==1 else {'samples':samples,'comparison':compare(samples)}
        report = json.dumps(result, indent=2)
        if args.output:
            with open(args.output,'x',encoding='utf-8') as f: f.write(report+'\n')
        print(report)
    except (ValueError,OSError,psutil.Error) as e:
        parser.exit(1, f'Diagnostic failed: {type(e).__name__}\n')

if __name__ == '__main__':
    main()
