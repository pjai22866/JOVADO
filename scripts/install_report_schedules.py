"""Replace Codex report schedules with the existing local launchd runtime."""
from pathlib import Path
import os,plistlib,shutil,subprocess,json
from hashlib import sha256
ROOT=Path(__file__).resolve().parents[1]
RUNTIME=Path.home()/'Library/Application Support/JOVADO/runtime'

def install():
    # Approval file is created only after the renderer preview has been visually reviewed.
    approval=ROOT/'docs/reports/daily-closing-renderer-approval.json'
    record=json.loads(approval.read_text());renderer=ROOT/'backend/app/services/daily_closing_render.py';reference=ROOT/'docs/reports/daily-closing-layout.pdf'
    assert sha256(renderer.read_bytes()).hexdigest()==record['renderer_sha256']
    assert sha256(reference.read_bytes()).hexdigest()==record['reference_sha256']
    (RUNTIME/'assets').mkdir(parents=True,exist_ok=True);shutil.copy2(reference,RUNTIME/'assets/daily-closing-layout.pdf')
    directory=RUNTIME/'reports/daily-closing';directory.mkdir(parents=True,exist_ok=True);shutil.copy2(approval,directory/'renderer-approved.json')
    for suffix,checks in [('daily-closing',[(20,45),(20,55),(21,10)]),('gcd-monthly',[(21,15)])]:
        runner='run_'+suffix.replace('-','_')+'.sh';target=RUNTIME/'scripts'/runner;shutil.copy2(ROOT/'scripts'/runner,target);target.chmod(0o755)
        label='com.jaimin.jovado.'+suffix;path=Path.home()/'Library/LaunchAgents'/f'{label}.plist'
        config={'Label':label,'ProgramArguments':[str(target)],'StartCalendarInterval':[{'Hour':h,'Minute':m} for h,m in checks],'EnvironmentVariables':{'TZ':'Asia/Kolkata'},'StandardOutPath':f'/tmp/jovado-{suffix}-launchd.log','StandardErrorPath':f'/tmp/jovado-{suffix}-launchd.log','ProcessType':'Background'}
        path.write_bytes(plistlib.dumps(config));domain=f'gui/{os.getuid()}'
        existing=subprocess.run(['launchctl','print',f'{domain}/{label}'],capture_output=True)
        if existing.returncode==0:subprocess.run(['launchctl','bootout',f'{domain}/{label}'],check=True)
        subprocess.run(['launchctl','bootstrap',domain,str(path)],check=True)
        subprocess.run(['launchctl','print',f'{domain}/{label}'],check=True,stdout=subprocess.DEVNULL)
        print(suffix+': local schedule installed; module enforces due date; no immediate send')

if __name__=='__main__':install()
