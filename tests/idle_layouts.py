"""Home layout probes. Synthetic media replaces only playback and cover art."""
import json
import time


def media_option(args):
    options = [arg for arg in args if arg == "--media" or arg.startswith("--media=")]
    if not options:
        return None
    if len(options) != 1 or options[0] not in ("--media=playing", "--media=quiet"):
        raise SystemExit("Choose exactly one of --media=playing or --media=quiet")
    if "--compare-layouts" not in args:
        raise SystemExit("--media requires --compare-layouts")
    return options[0].split("=")[1]


class MediaFixture:
    """Keep the real frontend timers. Never query or control a Windows session."""

    def __init__(self, api, mode):
        self.mode = mode
        self.reads = 0

        def playback(_api, action=None, expected=None):
            if action is None:
                self.reads += 1
            if mode == "quiet":
                return {"available": False}
            return dict(available=True, playing=True, title="Idle fixture", artist="Synthetic",
                        source="idle-fixture", actions=["previous", "pause", "next"])

        def playback_art(_api, source):
            return None

        # Preserve bound-method signatures for pywebview's bridge discovery.
        type(api).playback = playback
        type(api).playback_art = playback_art

    def verify(self, page):
        state = page.send("""(() => {
          const np = document.querySelector('#np');
          const visible = node => !!node && node.offsetWidth > 0 && node.offsetHeight > 0 &&
            getComputedStyle(node).visibility === 'visible';
          return [!!window.Look?.L.top, np.hidden, visible(np),
                  visible(np.querySelector('[data-play="pause"]:enabled')),
                  np.querySelector('.np-b').dataset.source === 'idle-fixture' &&
                  np.querySelector('b').textContent === 'Idle fixture'];
        })()""")
        playing = self.mode == "playing"
        if not self.reads or state != [True, not playing, playing, playing, playing]:
            raise AssertionError(f"Expected {self.mode} Home media, got {state} after {self.reads} playback reads")


def compare_layouts(page, measure, errors, repeats, fixture):
    for layout in ("sidebar", "dock", "compact"):
        button = json.dumps('[data-workspace-choice="' + layout + '"]')
        selected = f"document.querySelector({button})"
        page.send(f"{selected}.click(); true")
        time.sleep(15)
        check = ("!!S && !document.hidden && tab==='overview' && "
                 f"{selected}.getAttribute('aria-pressed')==='true' && "
                 f"!!document.querySelector('[data-workspace={layout}]')")
        mode = fixture.mode if fixture else "live"
        print("Home context", layout, "media", mode,
              page.send("[innerWidth,innerHeight,devicePixelRatio,document.hasFocus(),Look.mood()]"), flush=True)
        def require_home(phase):
            if not page.send(check):
                state = page.send(f"[!!S,document.hidden,tab,{selected}?.getAttribute('aria-pressed'),"
                                  "document.querySelector('[data-workspace]')?.dataset.workspace,document.hasFocus()]")
                raise AssertionError(f"{layout} {phase} [state, hidden, tab, pressed, workspace, focus] {state}")
        samples = []
        for i in range(repeats):
            label = "Home " + layout + (" " + str(i+1) if repeats > 1 else "")
            require_home("before sampling")
            page.send("""(() => {
              window.sampleHidden = false;
              window.sampleVisibility = () => { if (document.hidden) window.sampleHidden = true; };
              document.addEventListener("visibilitychange",window.sampleVisibility);
              return true;
            })()""")
            if fixture:
                fixture.verify(page)
                reads = fixture.reads
            samples.append(measure(label, 45))
            require_home("after sampling")
            if not page.send("""(() => {
              document.removeEventListener("visibilitychange",window.sampleVisibility);
              return window.sampleHidden === false;
            })()"""):
                raise AssertionError(f"{label} lost visibility or reloaded within sample")
            if fixture:
                fixture.verify(page)
                if fixture.reads <= reads:
                    raise AssertionError(f"{label} did not poll the {mode} media fixture")
                print(label, "verified", mode, "playback reads", fixture.reads-reads, flush=True)
        print("Home", layout, "maximum % of one core", round(max(samples), 3),
              "spread in points", round(max(samples)-min(samples), 3), flush=True)
        if max(samples) >= 5:
            errors.append(layout + " reached or exceeded 5% of one core")
