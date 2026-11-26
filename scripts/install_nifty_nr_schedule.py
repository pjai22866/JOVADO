"""Load an independent NR checker; do not kickstart or replay historic patterns."""
from pathlib import Path
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
import os,plistlib,shutil,subprocess
ROOT=Path(__file__).resolve().parents[1]
RUNTIME=Path.home()/'Library/Application Support/JOVADO/runtime'

def install():
    runner=RUNTIME/'scripts/run_nifty_nr.sh';runner.parent.mkdir(parents=True,exist_ok=True)
    shutil.copy2(ROOT/'scripts/run_nifty_nr.sh',runner);runner.chmod(0o755)
    label='com.jaimin.jovado.nifty-nr';domain=f'gui/{os.getuid()}'
    now=datetime.now(ZoneInfo('Asia/Kolkata'));earliest=now.replace(second=0,microsecond=0)+timedelta(minutes=5-now.minute%5)
    path=Path.home()/'Library/LaunchAgents'/f'{label}.plist'
    config={'Label':label,'ProgramArguments':[str(runner)],'StartInterval':60,'RunAtLoad':False,
        'EnvironmentVariables':{'TZ':'Asia/Kolkata','JOVADO_CONFIG_ENV_FILE':str(ROOT/'backend/.env'),'TRADON_NIFTY_NR_NOT_BEFORE':earliest.isoformat()},
        'StandardOutPath':'/tmp/tradon-nifty-nr.log','StandardErrorPath':'/tmp/tradon-nifty-nr.log','ProcessType':'Background'}
    path.write_bytes(plistlib.dumps(config))
    if subprocess.run(['launchctl','print',f'{domain}/{label}'],capture_output=True).returncode==0:subprocess.run(['launchctl','bootout',f'{domain}/{label}'],check=True)
    subprocess.run(['launchctl','bootstrap',domain,str(path)],check=True)
    subprocess.run(['launchctl','print',f'{domain}/{label}'],check=True,stdout=subprocess.DEVNULL)
    print('Nifty 5m/15m NR schedule loaded; first future boundary only; no kickstart/replay.')

if __name__=='__main__':install()
