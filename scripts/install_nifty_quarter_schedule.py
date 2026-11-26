"""Install a periodic local worker; no immediate launch/replay."""
from pathlib import Path
import os,plistlib,shutil,subprocess
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
ROOT=Path(__file__).resolve().parents[1]
RUNTIME=Path.home()/'Library/Application Support/JOVADO/runtime'

def install():
    runner=RUNTIME/'scripts/run_nifty_quarter_pulse.sh';runner.parent.mkdir(parents=True,exist_ok=True)
    shutil.copy2(ROOT/'scripts/run_nifty_quarter_pulse.sh',runner);runner.chmod(0o755)
    label='com.jaimin.jovado.nifty-quarter';domain=f'gui/{os.getuid()}'
    path=Path.home()/'Library/LaunchAgents'/f'{label}.plist'
    now=datetime.now(ZoneInfo('Asia/Kolkata'))
    earliest=now.replace(second=0,microsecond=0)+timedelta(minutes=15-now.minute%15)
    config={'Label':label,'ProgramArguments':[str(runner)],'StartInterval':60,'RunAtLoad':False,
        'EnvironmentVariables':{'TZ':'Asia/Kolkata','JOVADO_CONFIG_ENV_FILE':str(ROOT/'backend/.env'),'TRADON_NIFTY15_NOT_BEFORE':earliest.isoformat()},
        'StandardOutPath':'/tmp/tradon-nifty-quarter.log','StandardErrorPath':'/tmp/tradon-nifty-quarter.log','ProcessType':'Background'}
    path.write_bytes(plistlib.dumps(config))
    if subprocess.run(['launchctl','print',f'{domain}/{label}'],capture_output=True).returncode==0:
        subprocess.run(['launchctl','bootout',f'{domain}/{label}'],check=True)
    subprocess.run(['launchctl','bootstrap',domain,str(path)],check=True)
    subprocess.run(['launchctl','print',f'{domain}/{label}'],check=True,stdout=subprocess.DEVNULL)
    print('Nifty-only 15m schedule loaded; no immediate kickstart or historical replay.')

if __name__=='__main__':install()
