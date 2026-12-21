"""Install a fresh local copy. Never overwrite a skill or a library."""
import os,sys,shutil,subprocess
from pathlib import Path
def main():
    if sys.version_info < (3,10):
        raise SystemExit('请使用 Python 3.10 或更高版本')
    root=Path(__file__).resolve().parent
    home=Path(os.environ.get('CODEX_HOME') or Path.home()/'.codex').expanduser().resolve()
    target=home/'skills'/'badminton-replay-platform'
    if root!=target:
        if target.exists() or target.is_symlink():
            raise SystemExit(f'同名技能已经存在，未覆盖。请先核对 {target}')
        if any(p.is_symlink() for p in root.rglob('*')):
            raise SystemExit('安装包里出现符号链接，请重新解压')
        target.mkdir(parents=True,exist_ok=False)
        for name in ('SKILL.md','agents','references','scripts','assets','安装说明.md','install.py'):
            src=root/name
            if src.is_dir():
                shutil.copytree(src,target/name,ignore=shutil.ignore_patterns('__pycache__','.DS_Store','*.pyc'))
            else:shutil.copyfile(src,target/name)
    tool=target/'scripts/replay_library.py'
    subprocess.run([sys.executable,'-B','-X','utf8',str(tool),'init'],check=True)
    print('技能已安装到',target)
    if not shutil.which('ffmpeg'):
        print('尚未找到 FFmpeg，导入视频前请将 ffmpeg 加入 PATH。')
    print('请重启 Codex 并开启新会话。')
if __name__=='__main__':main()
