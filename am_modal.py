# AM render node di Modal GPU (T4) — controller: VPS utama
# Deploy: modal deploy am_modal.py
# Tes:    modal run am_modal.py
import modal

app = modal.App("am-render")

image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install(
        "curl", "xz-utils", "build-essential", "python3",
        "ffmpeg", "libegl1", "libgles2", "libegl-dev", "libgles-dev",
        "libegl-mesa0",
        "libgl1-mesa-dri", "pkg-config",
    )
    .run_commands(
        # Node 24 (am-render butuh >=24)
        "curl -sL https://nodejs.org/dist/v24.11.1/node-v24.11.1-linux-x64.tar.gz "
        "| tar xz -C /usr/local --strip-components=1",
        # am-render package (di-copy dari VPS saat build)
        "mkdir -p /tmp/amr-pkg /opt/amr && cd /opt/amr && npm init -y",
    )
    .add_local_dir("/opt/am-render-pkg", "/tmp/amr-pkg", copy=True)
    .run_commands(
        "cd /opt/amr && cp -r /tmp/amr-pkg ./amr-pkg && "
        "npm install ./amr-pkg @napi-rs/canvas 2>&1 | tail -1 && "
        "npx am-render setup 2>&1 | tail -40 && npx am-render doctor 2>&1 | tail -6",
    )
)

volume = modal.Volume.from_name("am-results", create_if_missing=True)

@app.function(image=image, timeout=600, volumes={"/results": volume})
def render(url: str, height: int = 480, fps: int = 30,
           start_ms: int = 0, duration_ms: int = 0, no_audio: bool = False):
    import subprocess, pathlib, time
    out = pathlib.Path("/results")
    name = f"{url.split('/')[-1][:24]}_{height}_{int(time.time())}.mp4"
    cmd = ["npx", "am-render", url, "--height", str(height), "--fps", str(fps),
           "--start-ms", str(start_ms), "--overwrite", "-o", f"/results/{name}"]
    if duration_ms:
        cmd += ["--duration-ms", str(duration_ms)]
    if no_audio:
        cmd += ["--no-audio"]
    t0 = time.time()
    r = subprocess.run(cmd, cwd="/opt/amr", capture_output=True, text=True, timeout=540)
    (out / (name + ".log")).write_text(r.stdout[-4000:] + "\n" + r.stderr[-2000:])
    if r.returncode != 0:
        return {"ok": False, "log": (r.stdout + r.stderr)[-1500:]}
    volume.commit()
    return {"ok": True, "file": f"/results/{name}", "secs": round(time.time() - t0, 1)}

@app.function(image=image, timeout=120)
def dbg():
    import subprocess
    out = subprocess.run(["npx", "am-render", "doctor"], cwd="/opt/amr", capture_output=True, text=True)
    return out.stdout[-600:] + "\n|ERR|\n" + out.stderr[-600:]

@app.function(image=image, timeout=120)
def try_render():
    import subprocess
    out = subprocess.run(
        ["npx", "am-render",
         "https://alightcreative.com/am/share/u/ImfZPcGWhIZNyfrfXwjmuxmoize2/p/zXi3akvOAS-e3a44ead34ae8bad",
         "--height", "480", "--duration-ms", "500", "--no-audio", "--overwrite",
         "-o", "/tmp/t.mp4", "--verbose"],
        cwd="/opt/amr", capture_output=True, text=True, timeout=100)
    return out.stdout[-2200:] + "\n|ERR|\n" + out.stderr[-2200:]

@app.function(image=image, timeout=300)
def build_gles():
    import subprocess
    out = subprocess.run(
        ["bash", "-c", "cd /opt/amr/amr-pkg/.native/package && npx -y node-gyp rebuild -j 2 2>&1 | grep -viE 'gyp info|_0x' | tail -50"],
        capture_output=True, text=True, timeout=240)
    return out.stdout[-2500:]

@app.local_entrypoint()
def go():
    print("== GLES BUILD =="); print(build_gles.remote())

@app.local_entrypoint()
def main(url: str, height: int = 480, duration_ms: int = 2000):
    res = render.remote(url, height=height, duration_ms=duration_ms, no_audio=True)
    print(res)
