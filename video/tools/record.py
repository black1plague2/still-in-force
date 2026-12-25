"""Films the real app at 1440 by 810 with double sharpness: every frame the browser paints is kept with its time, then joined at 30 frames a second.
Usage: python video/tools/record.py [laptop past ticket]      the app must be running on port 8321"""
import asyncio
import base64
import json
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote

from playwright.async_api import async_playwright

HERE = Path(__file__).parents[1]
OUT = HERE / "assets/footage"
URL = "http://localhost:8321/"
CLEAN = "html{scrollbar-width:none} *{cursor:none!important} ::-webkit-scrollbar{display:none}"


async def film(browser, name, play):
    ctx = await browser.new_context(viewport={"width": 1440, "height": 810}, device_scale_factor=2)
    page = await ctx.new_page()
    await page.add_init_script(f"document.addEventListener('DOMContentLoaded',()=>{{const s=document.createElement('style');s.textContent={json.dumps(CLEAN)};document.head.append(s)}})")
    cdp, frames, marks = await ctx.new_cdp_session(page), [], {}

    async def keep(e):
        frames.append((e["metadata"]["timestamp"], base64.b64decode(e["data"])))
        await cdp.send("Page.screencastFrameAck", {"sessionId": e["sessionId"]})
    cdp.on("Page.screencastFrame", lambda e: asyncio.ensure_future(keep(e)))
    start = [0.0]

    async def roll():
        start[0] = time.time()
        await cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 92, "maxWidth": 2880, "maxHeight": 1620, "everyNthFrame": 1})
    await play(page, roll, lambda k: marks.__setitem__(k, round(time.time() - start[0], 2)))
    end = time.time()
    await cdp.send("Page.stopScreencast")
    await ctx.close()
    raw = OUT / f"_{name}"
    raw.mkdir(parents=True, exist_ok=True)
    lines = []
    for i, (t, data) in enumerate(frames):
        (raw / f"{i:05}.jpg").write_bytes(data)
        until = frames[i + 1][0] if i + 1 < len(frames) else end
        first = min(t, start[0]) if i == 0 else t
        lines += [f"file '{i:05}.jpg'", f"duration {max(until - first, 0.001):.4f}"]
    (raw / "list.txt").write_text("\n".join(lines + [f"file '{len(frames) - 1:05}.jpg'"]))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(raw / "list.txt"), "-vf", "fps=30,scale=2880:1620,format=yuv420p",
                    "-c:v", "libx264", "-t", f"{end - start[0]:.2f}", "-crf", "16", "-preset", "fast", "-g", "15", str(OUT / f"{name}.mp4")], check=True)
    (OUT / f"{name}.json").write_text(json.dumps(marks))
    print(name, len(frames), "frames", round(end - start[0], 1), "s", marks, flush=True)


async def ask(page, text, mark):
    box = page.locator("#q")
    await box.click()
    await box.fill("")
    await box.press_sequentially(text, delay=38)
    mark("typed")
    await page.wait_for_timeout(350)
    await page.locator("#ask button[type=submit], #ask .btn-ink, #ask button").first.click()
    mark("asked")
    await page.wait_for_timeout(3200)


async def laptop(page, roll, mark):
    await page.goto(URL)
    await page.wait_for_timeout(2500)
    await roll()
    await page.wait_for_timeout(700)
    await ask(page, "What is the most a laptop for an officer may cost?", mark)
    mark("shown")
    await page.wait_for_timeout(1500)


async def past(page, roll, mark):
    await page.goto(URL + "?q=" + quote("What is the most a laptop for an officer may cost?"))
    await page.wait_for_timeout(3500)
    pin, track = await page.locator("#pin").bounding_box(), await page.locator("#track-in").bounding_box()
    await roll()
    await page.wait_for_timeout(700)
    y = track["y"] + 12        # on the red day label, clear of the order slips
    x0 = pin["x"]
    # the day 1 January 2021, found from two ticks the app itself draws
    ticks = await page.evaluate("[...document.querySelectorAll('.tick span')].map(s=>[s.textContent,s.getBoundingClientRect().left+s.getBoundingClientRect().width/2])")
    x1 = next(x for t, x in ticks if t.strip() == "2021")
    await page.mouse.move(x0, y)
    await page.mouse.down()
    mark("drag")
    for i in range(1, 111):
        k = i / 110
        k = k * k * (3 - 2 * k)
        await page.mouse.move(x0 + (x1 - x0) * k, y)
        await page.wait_for_timeout(16)
    await page.mouse.up()
    for _ in range(20):         # the last days one by one
        if await page.locator("#on").input_value() == "1 January 2021":
            break
        await page.keyboard.press("ArrowLeft")
        await page.wait_for_timeout(60)
    mark("stopped")
    await page.wait_for_timeout(2200)
    await page.evaluate("""async()=>{const t0=performance.now(); await new Promise(d=>{const f=t=>{const k=Math.min(1,(t-t0)/1300),e=k*k*(3-2*k);scrollTo(0,300*e);k<1?requestAnimationFrame(f):d()};requestAnimationFrame(f)})}""")
    mark("scrolled")
    await page.wait_for_timeout(3000)
    print(await page.locator("#on").input_value())


async def ticket(page, roll, mark):
    await page.goto(URL)
    await page.wait_for_timeout(2000)
    await page.locator("#q").fill("")
    await roll()
    await page.wait_for_timeout(500)
    await ask(page, "Do official air tickets still earn mileage points?", mark)
    mark("shown")
    await page.wait_for_timeout(1000)
    await page.evaluate("""async()=>{const h=document.querySelector('.papers .page, #papers .page').getBoundingClientRect(), to=Math.min(330,h.top+h.height*0.42-420), t0=performance.now();
      await new Promise(d=>{const f=t=>{const k=Math.min(1,(t-t0)/1800),e=k*k*(3-2*k);scrollTo(0,to*e);k<1?requestAnimationFrame(f):d()};requestAnimationFrame(f)})}""")
    mark("scrolled")
    await page.wait_for_timeout(2500)


async def main():
    jobs = dict(laptop=laptop, past=past, ticket=ticket)
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="msedge", headless=True, args=["--mute-audio"])
        for n in sys.argv[1:] or jobs:
            await film(browser, n, jobs[n])
        await browser.close()


asyncio.run(main())
