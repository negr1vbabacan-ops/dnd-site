"""Tek tikla guncelle + baslat: eski sunucuyu kapatir, kodu ceker, bagimliliklari ve .env'i
denetler, sunucuyu acar. Sunucu kapaninca/cokunce menu verir (yeniden baslat / guncelle / cik).

Yalniz standart kutuphane kullanir (venv yokken de calisir). Anahtar degeri hicbir zaman yazilmaz.

    python tools/guncelle_baslat.py              # normal: durdur + guncelle + baslat
    python tools/guncelle_baslat.py --dry-run    # hicbir sey degistirmeden ne olacagini yazar
    python tools/guncelle_baslat.py --no-update  # git adimini atla
    python tools/guncelle_baslat.py --dev        # .py degisince sunucuyu yeniden baslat (kayit durur)
    python tools/guncelle_baslat.py --check      # sunucu yerine rehearsal_launcher --check
"""

import argparse
import hashlib
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROJECT = ROOT / "PROJECT"
BRANCH = "feat/kamikaze-v10"
DEFAULT_PORT = 8765
#: Portu tutan surecin komut satirinda bunlardan biri varsa "Vaelthar sunucusu" sayilir.
OWN_MARKERS = ("rehearsal_launcher", "room_app", "guncelle_baslat")
WINDOWS = os.name == "nt"
#: tools/backup.py her calistiginda yeniden yazdigi, ama depoda izlenen dosyalar: yerel degisiklik sayilmaz,
#: guncellemeden once guvenle geri alinir (bir sonraki yedek yeniden uretir).
GENERATED_TRACKED = ("MANIFEST.sha256",)
STAMP_NAME = ".vaelthar-requirements.sha256"


def say(text=""):
    print(text, flush=True)


def step(number, title):
    say(f"\n[{number}/6] {title}")


def run(args, **kwargs):
    """Alt komutu calistirir; Turkce karakterler icin UTF-8 okur, hata atmaz."""
    kwargs.setdefault("capture_output", True)
    kwargs.setdefault("text", True)
    kwargs.setdefault("encoding", "utf-8")
    kwargs.setdefault("errors", "replace")
    try:
        return subprocess.run(args, **kwargs)
    except (OSError, subprocess.SubprocessError) as error:
        return subprocess.CompletedProcess(args, 127, "", str(error))


# ----------------------------------------------------------------------------- port / surec


def parse_netstat(text, port):
    """``netstat -ano`` ciktisindan ``port``u dinleyen PID'leri verir.

    Dil bagimsiz: durum kelimesine (LISTENING/DINLENIYOR) degil, karsi adresin ``:0`` olmasina bakar."""
    pids = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 5 or not parts[0].upper().startswith("TCP"):
            continue
        local, foreign, pid = parts[1], parts[2], parts[-1]
        if local.rsplit(":", 1)[-1] == str(port) and foreign.rsplit(":", 1)[-1] == "0" and pid.isdigit():
            if int(pid) not in pids:
                pids.append(int(pid))
    return pids


def parse_ss(text, port):
    """``ss -ltnp`` ciktisindan PID'ler (POSIX; test ve gelistirme icin)."""
    pids = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 4 and parts[3].rsplit(":", 1)[-1] == str(port):
            for pid in re.findall(r"pid=(\d+)", line):
                if int(pid) not in pids:
                    pids.append(int(pid))
    return pids


def listening_pids(port):
    if WINDOWS:
        return parse_netstat(run(["netstat", "-ano", "-p", "TCP"]).stdout, port)
    found = parse_ss(run(["ss", "-ltnpH"]).stdout, port)
    if not found:
        out = run(["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-t"]).stdout
        found = [int(x) for x in out.split() if x.isdigit()]
    return found


def process_info(pid):
    """(ad, komut_satiri) ya da ("", "") — okunamazsa kullanici sureci oldurulmez."""
    if WINDOWS:
        script = (
            "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
            f"$p=Get-CimInstance Win32_Process -Filter 'ProcessId={int(pid)}';"
            "if($p){$p.Name;$p.CommandLine}"
        )
        out = run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script]).stdout.splitlines()
        return (out[0].strip() if out else ""), (" ".join(out[1:]).strip() if len(out) > 1 else "")
    try:
        raw = Path(f"/proc/{int(pid)}/cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace").strip()
        name = Path(f"/proc/{int(pid)}/comm").read_text().strip()
        return name, raw
    except OSError:
        return "", ""


def is_vaelthar_server(command_line):
    low = command_line.lower()
    return any(marker in low for marker in OWN_MARKERS)


def kill_tree(pid):
    """Once nazikce, 3 sn sonra zorla (Windows'ta tum alt surecler dahil)."""
    if WINDOWS:
        run(["taskkill", "/PID", str(pid), "/T"])
        for _ in range(6):
            time.sleep(0.5)
            if pid not in listening_pids_any(pid):
                return
        run(["taskkill", "/PID", str(pid), "/T", "/F"])
    else:
        import signal

        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.kill(pid, sig)
            except OSError:
                return
            for _ in range(6):
                time.sleep(0.5)
                if not pid_alive(pid):
                    return


def pid_alive(pid):
    if WINDOWS:
        out = run(["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"]).stdout
        return f'"{pid}"' in out
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    # zombi sayilmasin
    try:
        return Path(f"/proc/{pid}/stat").read_text().split(")")[-1].split()[0] != "Z"
    except OSError:
        return False


def listening_pids_any(pid):
    return [pid] if pid_alive(pid) else []


def free_port(port, dry_run=False):
    """Portu tutan Vaelthar sunucusunu kapatir. Baska program tutuyorsa dokunmaz; (ok, mesaj) doner."""
    holders = listening_pids(port)
    if not holders:
        say(f"  Port {port} bos.")
        return True
    for pid in holders:
        name, command = process_info(pid)
        if not is_vaelthar_server(command):
            say(f"  HATA: Port {port} baska bir programda: {name or '?'} (PID {pid}).")
            say("  Bu bir Vaelthar sunucusu degil, dokunmadim. Programi kendin kapat ya da --port ile baska port sec.")
            return False
        if dry_run:
            say(f"  [dry-run] Eski Vaelthar sunucusu kapatilacak: {name} (PID {pid}).")
            continue
        say(f"  Eski Vaelthar sunucusu kapatiliyor: {name} (PID {pid})...")
        kill_tree(pid)
    if dry_run:
        return True
    for _ in range(20):
        if not listening_pids(port):
            say(f"  Port {port} bosaldi.")
            return True
        time.sleep(0.5)
    say(f"  HATA: Port {port} 10 sn sonra hala dolu. Pencereyi elle kapat ve tekrar dene.")
    return False


# ----------------------------------------------------------------------------- git


def git(*args):
    return run(["git", *args], cwd=ROOT)


def head_line():
    short = git("rev-parse", "--short", "HEAD").stdout.strip()
    subject = git("log", "-1", "--format=%s").stdout.strip()
    branch = git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    return branch, short, subject


def update_code(dry_run=False):
    """(devam_edilebilir, requirements_degisti). Yerel degisiklik varsa durur ve net soyler."""
    if git("--version").returncode != 0:
        say("  UYARI: git bulunamadi, guncelleme atlandi.")
        return True, False
    if git("rev-parse", "--is-inside-work-tree").returncode != 0:
        say("  UYARI: Bu klasor bir git deposu degil, guncelleme atlandi.")
        return True, False
    branch, before, _ = head_line()
    if branch != BRANCH:
        say(f"  UYARI: Su an '{branch}' dalindasin, '{BRANCH}' degil. Dal degistirmiyorum; guncelleme atlandi.")
        say(f"  Istersen: git checkout {BRANCH}")
        return True, False
    # Takip edilen dosyalarda degisiklik varsa ff-only guvenli degil: dur ve soyle (izlenmeyenler engellemez).
    status = [line for line in git("status", "--porcelain", "--untracked-files=no").stdout.splitlines() if line.strip()]
    generated = [line for line in status if line[3:].strip().strip('"') in GENERATED_TRACKED]
    dirty = [line for line in status if line not in generated]
    if dirty:
        say(f"  DURDUM: {len(dirty)} dosyada yerel degisiklik var, uzerine yazmamak icin guncellemedim:")
        for line in dirty[:8]:
            say("    " + line)
        if len(dirty) > 8:
            say(f"    ... ve {len(dirty) - 8} dosya daha")
        say("  Cozum: degisiklikleri sakla/at (git stash  ya da  git restore .) ve tekrar calistir.")
        return False, False
    if generated and not dirty:
        names = [line[3:].strip().strip('"') for line in generated]
        if dry_run:
            say("  [dry-run] Yedek ciktisi geri alinacak: " + ", ".join(names))
        else:
            git("restore", "--staged", "--worktree", "--", *names)
            say("  Yedegin urettigi dosya geri alindi (yerel degisiklik sayilmaz): " + ", ".join(names))
    fetched = git("fetch", "origin", BRANCH)
    if fetched.returncode != 0:
        say("  UYARI: git fetch basarisiz (ag yok mu?). Mevcut kodla devam ediyorum.")
        say(
            "  " + (fetched.stderr or fetched.stdout).strip().splitlines()[-1]
            if (fetched.stderr or fetched.stdout).strip()
            else ""
        )
        return True, False
    remote = git("rev-parse", f"origin/{BRANCH}").stdout.strip()
    local_full = git("rev-parse", "HEAD").stdout.strip()
    if remote == local_full:
        say(f"  Zaten guncel ({before}).")
        return True, False
    behind = git("rev-list", "--count", f"HEAD..origin/{BRANCH}").stdout.strip()
    ahead = git("rev-list", "--count", f"origin/{BRANCH}..HEAD").stdout.strip()
    if ahead not in ("", "0"):
        say(f"  DURDUM: Yerelde origin'de olmayan {ahead} commit var; ff-only birlestirme yapilamaz.")
        say(
            "  Cozum: bu commit'leri bir dala al ya da  git reset --hard origin/"
            + BRANCH
            + "  (dikkat: commit'leri siler)."
        )
        return False, False
    if dry_run:
        say(f"  [dry-run] {behind} yeni commit cekilecek ({before} -> {remote[:7]}).")
        return True, False
    changed_before = git("diff", "--name-only", "HEAD", f"origin/{BRANCH}").stdout.split()
    merged = git("merge", "--ff-only", f"origin/{BRANCH}")
    if merged.returncode != 0:
        say("  DURDUM: ff-only birlestirme basarisiz:")
        say("  " + (merged.stderr or merged.stdout).strip())
        return False, False
    say(f"  Guncellendi: {before} -> {head_line()[1]}  ({behind} commit, {len(changed_before)} dosya).")
    return True, any(path.endswith("requirements.txt") for path in changed_before)


# ----------------------------------------------------------------------------- venv / bagimlilik


def venv_python():
    return ROOT / ".venv" / ("Scripts/python.exe" if WINDOWS else "bin/python")


def requirements_digest():
    return hashlib.sha256((PROJECT / "requirements.txt").read_bytes()).hexdigest()


def ensure_venv(force=False, dry_run=False):
    """.venv'i olusturur ve requirements degistiyse kurar. Basariliysa True."""
    python = venv_python()
    stamp = ROOT / ".venv" / STAMP_NAME
    if not python.is_file():
        if sys.version_info < (3, 10):
            say(f"  HATA: Python {sys.version.split()[0]} cok eski; 3.10+ (onerilen 3.13) gerekir.")
            return False
        if dry_run:
            say("  [dry-run] .venv yok, olusturulacak ve bagimliliklar kurulacak.")
            return True
        say("  .venv yok, olusturuluyor (birkac dakika surebilir)...")
        if subprocess.call([sys.executable, "-m", "venv", str(ROOT / ".venv")]) != 0:
            say("  HATA: venv olusturulamadi.")
            return False
        force = True
    digest = requirements_digest()
    current = stamp.read_text().strip() if stamp.is_file() else ""
    if not force and current == digest:
        say("  Bagimliliklar guncel.")
        return True
    if dry_run:
        say("  [dry-run] requirements.txt degisti/ilk kurulum: pip install calisacak.")
        return True
    say("  Bagimliliklar kuruluyor (PROJECT\\requirements.txt)...")
    code = subprocess.call(
        [str(python), "-m", "pip", "install", "--disable-pip-version-check", "-r", str(PROJECT / "requirements.txt")]
    )
    if code != 0:
        say("  HATA: pip install basarisiz. Ag baglantisini kontrol et ve tekrar dene.")
        return False
    stamp.write_text(digest, encoding="utf-8")
    say("  Bagimliliklar hazir.")
    return True


# ----------------------------------------------------------------------------- .env (yalniz adlar)


def env_report():
    """Anahtar adlari ve onay durumu; DEGER YAZILMAZ. (tamam_mi, satirlar) doner."""
    sys.path.insert(0, str(ROOT))
    from tools import rehearsal_launcher as launcher

    found = [path for path in launcher.env_files() if path.is_file()]
    values = {}
    for path in found:
        try:
            lines = path.read_text(encoding="utf-8-sig").splitlines()
        except (OSError, UnicodeError):
            continue
        for line in lines:
            parsed = launcher.parse_env_line(line)
            if parsed and parsed[1]:
                values.setdefault(parsed[0], parsed[1])
    for name in launcher.CHAIN_SETTINGS + tuple(launcher.KEY_NAMES.values()):
        if os.environ.get(name):
            values[name] = os.environ[name]
    lines = []
    if found:
        lines.append(
            "Okunan .env: " + ", ".join(str(p.relative_to(ROOT)) if ROOT in p.parents else p.name for p in found)
        )
    else:
        lines.append(f"UYARI: .env bulunamadi. Olusturulacak yer: {PROJECT / '.env'}")
    keys = [provider for provider, name in launcher.KEY_NAMES.items() if values.get(name)]
    approved = {item.strip().lower() for item in values.get("VAELTHAR_FREE_TIER", "").split(",") if item.strip()}
    for provider, name in launcher.KEY_NAMES.items():
        state = (
            "yok" if provider not in keys else ("var + ucretsiz onayli" if provider in approved else "var, ONAY YOK")
        )
        lines.append(f"  {name}: {state}")
    usable = [provider for provider in keys if provider in approved]
    if not usable:
        lines.append(
            f"SORUN: Onayli ucretsiz anahtar yok. {PROJECT / '.env'} dosyasina anahtar ve "
            "VAELTHAR_FREE_TIER=gemini (ya da groq/openrouter) satiri ekle."
        )
    return bool(usable), lines


# ----------------------------------------------------------------------------- sunucu


def watch_files():
    ignored = {"tests", "__pycache__", "audio", "WORLDS"}
    for path in PROJECT.rglob("*.py"):
        if not ignored.intersection(path.relative_to(PROJECT).parts):
            yield path


def snapshot():
    state = {}
    for path in watch_files():
        try:
            state[path] = path.stat().st_mtime_ns
        except OSError:
            pass
    return state


def server_command(python, check, port):
    command = [str(python), "-B", str(ROOT / "tools" / "rehearsal_launcher.py")]
    if check:
        command.append("--check")
    return command


def serve_once(python, check, port, dev, browse=True):
    """Sunucuyu calistirir. Donus: (cikis_kodu, yeniden_yuklendi_mi). ``browse``: tarayici acilsin mi."""
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}
    if not browse:
        env["VAELTHAR_NO_BROWSER"] = "1"  # acik sekme sunucuya kendisi baglanir
    proc = subprocess.Popen(server_command(python, check, port), cwd=ROOT, env=env)
    try:
        if not dev:
            return proc.wait(), False
        before = snapshot()
        while proc.poll() is None:
            time.sleep(1)
            now = snapshot()
            if now != before:
                time.sleep(1)  # kaydetme bitsin
                changed = [p.name for p in now if now.get(p) != before.get(p)]
                say(f"\n[dev] Kod degisti ({', '.join(changed[:3])}); sunucu yeniden baslatiliyor. Oyun kaydi durur.")
                kill_tree(proc.pid)
                return 0, True
        return proc.returncode, False
    except KeyboardInterrupt:
        # Ctrl+C konsolda alt sureci de durdurur; bitmesini bekle.
        try:
            return proc.wait(timeout=12), False
        except subprocess.TimeoutExpired:
            kill_tree(proc.pid)
            return 130, False


def ask_menu(crashed, code):
    say("")
    say("=" * 60)
    say(("SUNUCU COKTU (cikis kodu %s)." % code) if crashed else "Sunucu kapandi.")
    say("  [R] Yeniden baslat (guncelleme yapmadan)")
    say("  [G] Guncelle ve yeniden baslat")
    say("  [Q] Cik")
    say("=" * 60)
    while True:
        try:
            answer = input("Seciminiz (R/G/Q): ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return "q"
        if answer in ("r", "g", "q"):
            return answer
        say("R, G ya da Q yaz.")


def version_line():
    branch, short, subject = head_line()
    return f"Surum: {ROOT.name} | {branch}@{short} | {subject}"


def full_cycle(args):
    """Durdur -> guncelle -> bagimlilik -> .env -> surum. Sunucuyu acmaya hazirsa True."""
    step(1, "Eski sunucu denetleniyor")
    if not free_port(args.port, args.dry_run):
        return False
    step(2, "Kod guncelleniyor" if not args.no_update else "Kod guncellemesi atlandi (--no-update)")
    requirements_changed = False
    if not args.no_update:
        ok, requirements_changed = update_code(args.dry_run)
        if not ok:
            return False
    step(3, "Python ortami ve bagimliliklar")
    if not ensure_venv(force=requirements_changed, dry_run=args.dry_run):
        return False
    if not args.dry_run and not args.check:
        # Kurulamazsa oyun yine acilir: yalniz yedek ses eksik kalir.
        subprocess.call([str(venv_python()), str(ROOT / "tools" / "ses_modeli_kur.py")])
    step(4, ".env denetleniyor (degerler yazilmaz)")
    ready, lines = env_report()
    for line in lines:
        say("  " + line)
    if not ready and not args.check:
        say("  Sunucu anahtarsiz baslamaz; once .env'i duzelt.")
        return False
    step(5, "Surum")
    say("  " + version_line())
    return True


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="hicbir sey degistirmeden raporla")
    parser.add_argument("--no-update", action="store_true", help="git guncellemesini atla")
    parser.add_argument("--dev", action="store_true", help=".py degisince sunucuyu yeniden baslat")
    parser.add_argument("--check", action="store_true", help="sunucu yerine rehearsal_launcher --check")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    say(f"Vaelthar tek tik | klasor: {ROOT}")
    ready = full_cycle(args)
    if args.dry_run:
        say(
            "\n[dry-run] bitti; hicbir sey degistirilmedi/baslatilmadi."
            if ready
            else "\n[dry-run] sorun var (yukari bak)."
        )
        return 0 if ready else 1
    browse = True
    while True:
        if ready:
            step(
                6,
                "Sunucu aciliyor"
                + (" (gelistirici modu: .py degisince yeniden baslar, kayit durur)" if args.dev else ""),
            )
            say("  Durdurmak icin Ctrl+C. Adres/CA/Log satirlari asagida.\n")
            while True:
                code, reloaded = serve_once(venv_python(), args.check, args.port, args.dev, browse)
                browse = False
                if not reloaded:
                    break
                free_port(args.port)
            if args.check:
                return code
            crashed = code not in (0, 130, -2, 3221225786)  # 0, Ctrl+C
            choice = ask_menu(crashed, code)
        else:
            say("\nBaslatilamadi. Sorunu duzelttikten sonra:")
            say("  [G] Tekrar dene   [Q] Cik")
            try:
                choice = "g" if input("Seciminiz (G/Q): ").strip().lower() == "g" else "q"
            except (EOFError, KeyboardInterrupt):
                choice = "q"
        if choice == "q":
            return 0 if ready else 1
        if choice == "g":
            args.no_update = False
            ready = full_cycle(args)
        else:
            say("")
            ready = free_port(args.port)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
