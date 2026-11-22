"""Install this report using the same per-user launchd runtime as other alerts."""
from pathlib import Path
import os,plistlib,shutil,subprocess

ROOT=Path(__file__).resolve().parents[1]
RUNTIME=Path.home()/'Library/Application Support/JOVADO/runtime'
LABEL='com.jaimin.jovado.delivery-radar'

def install():
    target=RUNTIME/'scripts/run_delivery_radar.sh'
    assert (RUNTIME/'backend/app/services/delivery_radar_delivery.py').is_file(),'Deploy backend before installing schedule'
    target.parent.mkdir(parents=True,exist_ok=True)
    shutil.copy2(ROOT/'scripts/run_delivery_radar.sh',target);target.chmod(0o755)
    path=Path.home()/'Library/LaunchAgents'/f'{LABEL}.plist';path.parent.mkdir(parents=True,exist_ok=True)
    config={'Label':LABEL,'ProgramArguments':[str(target)],'StartCalendarInterval':[{'Hour':h,'Minute':m} for h,m in ((21,0),(21,15),(21,30),(22,0))],
            'EnvironmentVariables':{'TZ':'Asia/Kolkata'},'StandardOutPath':'/tmp/jovado-delivery-radar-launchd.log','StandardErrorPath':'/tmp/jovado-delivery-radar-launchd.log','ProcessType':'Background'}
    temporary=path.with_suffix('.plist.tmp');temporary.write_bytes(plistlib.dumps(config));temporary.replace(path)
    domain=f'gui/{os.getuid()}';existing=subprocess.run(['launchctl','print',f'{domain}/{LABEL}'],capture_output=True,text=True)
    if existing.returncode==0:subprocess.run(['launchctl','bootout',f'{domain}/{LABEL}'],check=True)
    subprocess.run(['launchctl','bootstrap',domain,str(path)],check=True)
    subprocess.run(['launchctl','print',f'{domain}/{LABEL}'],check=True,stdout=subprocess.DEVNULL)
    print('Delivery Rotation schedule loaded: 21:00 IST, pending-data retries; same-session recipient ledger prevents duplicate sends.')

if __name__=='__main__':install()
