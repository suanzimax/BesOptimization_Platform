"""Interactive single-profile publication; no persistent service or auto-loading."""
from pathlib import Path
import subprocess
import secrets
from profiles import Target
from receipt import Receipt
from delivery import publish

def choose(prompt):
    script='POSIX path of (choose file with prompt "' + prompt + '" of type {"txt"})'
    r=subprocess.run(['osascript','-e',script],capture_output=True,text=True)
    if r.returncode:raise SystemExit('已取消。')
    p=Path(r.stdout.rstrip('\n'))
    if not p.is_file() or p.suffix.lower()!='.txt' or p.stat().st_size>4096:
        raise ValueError('请选择不超过 4096 字节的 TXT。')
    return p.name,p.read_bytes()

def main():
    ref,baseline=choose('选择本场已核对的基准 TXT')
    name,data=choose('选择待发送的历史格式 Set-up TXT')
    job=Receipt(Target.prepare(data,baseline))
    print('基准',ref,'\n候选',name,'\n校验通过，原文件 SHA-256',job.target.digest)
    if input('仅提供文件下载，不进行 Load 或 Apply。确认请输入 YES 并回车。')!='YES':
        return
    if publish('DM_'+job.job[:12]+'.txt',job.target.data,secrets.token_hex(4),300):
        job.sent()
        print('已发送，尚未确认本轮文件落盘或原厂加载。',job.job)
if __name__=='__main__':
    try:main()
    except (OSError,ValueError) as e:raise SystemExit(str(e))
