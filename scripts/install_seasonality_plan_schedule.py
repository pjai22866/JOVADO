"""Install calendar-day local checks without triggering an immediate Telegram send."""
from pathlib import Path
import os,plistlib,shutil,subprocess
ROOT=Path(__file__).resolve().parents[1]
RUNTIME=Path.home()/'Library/Application Support/JOVADO/runtime'

def install():
    runner=RUNTIME/'scripts/run_seasonality_plan.sh';shutil.copy2(ROOT/'scripts/run_seasonality_plan.sh',runner);runner.chmod(0o755)
    label='com.jaimin.jovado.seasonality-plan';path=Path.home()/'Library/LaunchAgents'/f'{label}.plist';domain=f'gui/{os.getuid()}'
    config={'Label':label,'ProgramArguments':[str(runner)],'StartCalendarInterval':[{'Hour':21,'Minute':20},{'Hour':21,'Minute':45}],'EnvironmentVariables':{'TZ':'Asia/Kolkata','JOVADO_CONFIG_ENV_FILE':str(ROOT/'backend/.env')},'StandardOutPath':'/tmp/jovado-seasonality-plan-launchd.log','StandardErrorPath':'/tmp/jovado-seasonality-plan-launchd.log','ProcessType':'Background'}
    path.write_bytes(plistlib.dumps(config))
    if subprocess.run(['launchctl','print',f'{domain}/{label}'],capture_output=True).returncode==0:subprocess.run(['launchctl','bootout',f'{domain}/{label}'],check=True)
    subprocess.run(['launchctl','bootstrap',domain,str(path)],check=True)
    subprocess.run(['launchctl','print',f'{domain}/{label}'],check=True,stdout=subprocess.DEVNULL)
    print('Loaded daily 21:20 / 21:45 IST checks; due phases only; no immediate send.')

if __name__=='__main__':install()
