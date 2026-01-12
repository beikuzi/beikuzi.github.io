import os
import sys
import time
import json
import subprocess
from pathlib import Path
from typing import Optional, Tuple, List, Dict

# Windows 下隐藏子进程窗口的标志
SUBPROCESS_FLAGS = subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0

def get_script_dir() -> Path:
    """获取脚本或exe所在目录（兼容PyInstaller打包）"""
    if getattr(sys, 'frozen', False):
        # 打包后的exe环境
        # sys.executable 是 exe 的完整路径
        return Path(sys.executable).resolve().parent
    else:
        # 普通Python脚本环境
        return Path(__file__).resolve().parent

def load_config(config_file: Path) -> Dict:
    """加载配置文件，如果不存在则创建默认配置"""
    if config_file.exists():
        try:
            with open(config_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            print(f'警告: 读取配置文件失败: {e}')
            print('使用默认配置')
    # 创建默认配置
    default_config = {
        "base_dir": ".",
        "src": "music",
        "out_audio": "music_m4a",
        "out_cover": "music_covers"
    }
    try:
        config_file.parent.mkdir(parents=True, exist_ok=True)
        with open(config_file, 'w', encoding='utf-8') as f:
            json.dump(default_config, f, indent=4, ensure_ascii=False)
        print(f'已创建默认配置文件: {config_file}')
    except Exception as e:
        print(f'警告: 创建配置文件失败: {e}')
    return default_config

def which_ffmpeg() -> Optional[str]:
    # 优先使用脚本/exe旁边的 ffmpeg.exe
    script_dir = get_script_dir()
    local = script_dir / 'ffmpeg.exe'
    if local.exists():
        return str(local)
    env_bin = os.environ.get('FFMPEG_BIN')
    if env_bin:
        p = Path(env_bin)
        if p.exists():
            return str(p)
    name = 'ffmpeg'
    try:
        p = subprocess.run([name, '-version'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, creationflags=SUBPROCESS_FLAGS)
        if p.returncode == 0:
            return name
    except Exception:
        pass
    exe = 'ffmpeg.exe'
    try:
        p = subprocess.run([exe, '-version'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, creationflags=SUBPROCESS_FLAGS)
        if p.returncode == 0:
            return exe
    except Exception:
        pass
    return None

def run_cmd(cmd: List[str]) -> Tuple[bool, str, str]:
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=SUBPROCESS_FLAGS)
        return p.returncode == 0, p.stdout.decode(errors='ignore'), p.stderr.decode(errors='ignore')
    except Exception as e:
        return False, '', str(e)

def convert_to_m4a(ffmpeg: str, src: Path, out_dir: Path, force: bool = False, bitrate: str = '192k', copy_if_m4a: bool = True) -> Optional[Path]:
    # 确保输出目录存在
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = src.stem
    out = out_dir / f"{stem}.m4a"
    if out.exists() and not force:
        return out
    if src.suffix.lower() == '.m4a' and copy_if_m4a:
        cmd = [ffmpeg, '-y', '-i', str(src), '-vn', '-c:a', 'copy', '-af', 'asetpts=PTS-STARTPTS', '-movflags', '+faststart+use_metadata_tags', '-map_metadata', '-1', str(out)]
    else:
        cmd = [ffmpeg, '-y', '-i', str(src), '-vn', '-c:a', 'aac', '-b:a', bitrate, '-af', 'asetpts=PTS-STARTPTS', '-movflags', '+faststart+use_metadata_tags', '-map_metadata', '-1', str(out)]
    ok, stdout, stderr = run_cmd(cmd)
    if not ok:
        print(f'转换失败: {src.name} -> {out.name}')
        if stderr:
            print(f'错误信息: {stderr[:200]}')  # 只显示前200个字符
    return out if ok and out.exists() else None

def extract_cover_ffmpeg(ffmpeg: str, src: Path, cover_out: Path) -> bool:
    if cover_out.exists():
        return True
    # 先提取封面到临时文件，尝试多种方法
    temp_cover = cover_out.parent / f"{cover_out.stem}_temp.jpg"
    cover_out.parent.mkdir(parents=True, exist_ok=True)
    
    # 方法1: 直接提取视频流
    cmd = [ffmpeg, '-y', '-i', str(src), '-map', '0:v:0?', '-c', 'copy', str(temp_cover)]
    ok, _, _ = run_cmd(cmd)
    if not ok or not temp_cover.exists():
        # 方法2: 使用 -an 和 -vn 提取第一帧
        cmd = [ffmpeg, '-y', '-i', str(src), '-an', '-vcodec', 'copy', str(temp_cover)]
        ok, _, _ = run_cmd(cmd)
    if not ok or not temp_cover.exists():
        # 方法3: 转换为图片格式
        cmd = [ffmpeg, '-y', '-i', str(src), '-an', '-vframes', '1', '-q:v', '2', str(temp_cover)]
        ok, _, _ = run_cmd(cmd)
    
    if not ok or not temp_cover.exists():
        return False
    
    # 转换为 webp 格式
    cmd = [ffmpeg, '-y', '-i', str(temp_cover), '-c:v', 'libwebp', '-quality', '80', str(cover_out)]
    ok, _, _ = run_cmd(cmd)
    # 删除临时文件
    if temp_cover.exists():
        try:
            temp_cover.unlink()
        except Exception:
            pass
    return ok and cover_out.exists()

def extract_cover_mutagen(ffmpeg: str, src: Path, cover_out: Path) -> bool:
    try:
        from mutagen import File as MFile
        from mutagen.id3 import ID3, APIC
        from mutagen.mp4 import MP4, MP4Cover
        a = MFile(str(src))
        if a is None:
            return False
        data = None
        ext = 'jpg'
        if isinstance(a, MP4):
            covr = a.tags.get('covr')
            if covr and len(covr) > 0:
                c = covr[0]
                data = bytes(c)
                if isinstance(c, MP4Cover) and c.imageformat == MP4Cover.FORMAT_PNG:
                    ext = 'png'
        else:
            if hasattr(a, 'tags') and isinstance(a.tags, ID3):
                pics = a.tags.getall('APIC')
                if pics:
                    ap: APIC = pics[0]
                    data = ap.data
                    mt = (ap.mime or '').lower()
                    if 'png' in mt:
                        ext = 'png'
        if not data:
            return False
        # 先保存为临时文件
        temp_cover = cover_out.parent / f"{cover_out.stem}_temp.{ext}"
        cover_out.parent.mkdir(parents=True, exist_ok=True)
        with open(temp_cover, 'wb') as f:
            f.write(data)
        # 使用 ffmpeg 转换为 webp
        cmd = [ffmpeg, '-y', '-i', str(temp_cover), '-c:v', 'libwebp', '-quality', '80', str(cover_out)]
        ok, _, _ = run_cmd(cmd)
        # 删除临时文件
        if temp_cover.exists():
            try:
                temp_cover.unlink()
            except Exception:
                pass
        return ok and cover_out.exists()
    except Exception:
        return False

def process_file(ffmpeg: str, src: Path, out_audio_dir: Path, out_cover_dir: Path, force: bool, bitrate: str, copy_if_m4a: bool) -> tuple[bool, bool, Path]:
    t0 = time.time()
    print(f'处理: {src.name}')
    out_m4a = convert_to_m4a(ffmpeg, src, out_audio_dir, force, bitrate, copy_if_m4a)
    ok_audio = out_m4a is not None
    if ok_audio:
        print(f'  ✓ 音频转换成功: {out_m4a.name}')
    else:
        print(f'  ✗ 音频转换失败: {src.name}')
    stem = src.stem
    cover_webp = out_cover_dir / f"{stem}.webp"
    has_cover = cover_webp.exists()
    if not has_cover or force:
        ok_cover = extract_cover_ffmpeg(ffmpeg, src, cover_webp)
        if not ok_cover:
            ok_cover = extract_cover_mutagen(ffmpeg, src, cover_webp)
        if ok_cover:
            print(f'  ✓ 封面提取成功: {cover_webp.name}')
        else:
            print(f'  ✗ 封面提取失败: {src.name}')
    else:
        ok_cover = True
        print(f'  - 封面已存在: {cover_webp.name}')
    _ = time.time() - t0
    return ok_audio, ok_cover, out_m4a or out_audio_dir / f"{stem}.m4a"

def main(argv: list[str]) -> int:
    import argparse
    # 确定配置文件路径（使用兼容打包环境的函数）
    script_dir = get_script_dir()
    config_file = script_dir / '.config' / 'music_convert.json'
    
    # 加载配置
    config = load_config(config_file)
    
    # 解析命令行参数
    parser = argparse.ArgumentParser(add_help=True)
    parser.add_argument('--src', type=str, default=None, help='源目录（覆盖配置文件）')
    parser.add_argument('--out-audio', type=str, default=None, help='音频输出目录（覆盖配置文件）')
    parser.add_argument('--out-cover', type=str, default=None, help='封面输出目录（覆盖配置文件）')
    parser.add_argument('--base-dir', type=str, default=None, help='主目录（覆盖配置文件）')
    parser.add_argument('--force', action='store_true')
    parser.add_argument('--bitrate', type=str, default='192k')
    parser.add_argument('--workers', type=int, default=1)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--copy-if-m4a', action='store_true')
    args = parser.parse_args(argv)
    
    # 确定主目录（命令行参数优先，然后是配置文件，最后是脚本目录）
    base_dir_str = args.base_dir or config.get('base_dir', '.')
    if base_dir_str == '.':
        base_dir = script_dir
    else:
        base_dir = Path(base_dir_str).resolve()
        if not base_dir.is_absolute():
            base_dir = (script_dir / base_dir_str).resolve()
    
    # 确定各个目录（命令行参数优先，然后是配置文件）
    src_rel = args.src or config.get('src', 'music')
    out_audio_rel = args.out_audio or config.get('out_audio', 'music_m4a')
    out_cover_rel = args.out_cover or config.get('out_cover', 'music_covers')
    
    # 构建完整路径（相对于主目录）
    # 如果路径是绝对路径，直接使用；否则相对于主目录
    def resolve_path(path_str: str, base: Path) -> Path:
        p = Path(path_str)
        if p.is_absolute():
            return p
        return (base / path_str).resolve()
    
    src_dir = resolve_path(src_rel, base_dir)
    out_audio_dir = resolve_path(out_audio_rel, base_dir)
    out_cover_dir = resolve_path(out_cover_rel, base_dir)
    
    ffmpeg = which_ffmpeg()
    if not ffmpeg:
        print('错误: 未找到 ffmpeg')
        print('请确保脚本目录下有 ffmpeg.exe 文件')
        return 1
    print(f'使用 ffmpeg: {ffmpeg}')
    print(f'主目录: {base_dir.absolute()}')
    if not src_dir.exists():
        print(f'错误: 源目录不存在: {src_dir.absolute()}')
        return 1
    out_audio_dir.mkdir(parents=True, exist_ok=True)
    out_cover_dir.mkdir(parents=True, exist_ok=True)
    print(f'源目录: {src_dir.absolute()}')
    print(f'音频输出目录: {out_audio_dir.absolute()}')
    print(f'封面输出目录: {out_cover_dir.absolute()}')
    exts = {'.mp3', '.m4a', '.ogg', '.wav'}
    files = [p for p in sorted(src_dir.glob('*')) if p.is_file() and p.suffix.lower() in exts]
    total = len(files)
    if total == 0:
        print(f'警告: 在 {src_dir} 中未找到音频文件（支持格式: {", ".join(exts)}）')
        return 0
    print(f'找到 {total} 个音频文件')
    if args.dry_run:
        for p in files:
            print(str(p))
        print(f'planned={total}')
        return 0
    ok_a = 0
    ok_c = 0
    results = []
    if args.workers > 1:
        from concurrent.futures import ThreadPoolExecutor, as_completed
        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
            futs = [ex.submit(process_file, ffmpeg, p, out_audio_dir, out_cover_dir, args.force, args.bitrate, args.copy_if_m4a) for p in files]
            for f in as_completed(futs):
                a_ok, c_ok, outp = f.result()
                ok_a += 1 if a_ok else 0
                ok_c += 1 if c_ok else 0
                results.append((a_ok, c_ok, outp))
    else:
        for p in files:
            a_ok, c_ok, outp = process_file(ffmpeg, p, out_audio_dir, out_cover_dir, args.force, args.bitrate, args.copy_if_m4a)
            ok_a += 1 if a_ok else 0
            ok_c += 1 if c_ok else 0
            results.append((a_ok, c_ok, outp))
    print(f'processed={total} audio_ok={ok_a} cover_ok={ok_c}')
    return 0

if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))