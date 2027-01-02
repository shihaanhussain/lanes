"""Desktop controls integrated with the Lanes API."""
import json, os, threading, time, ctypes
from pathlib import Path
import psutil
import hw, lanes, store, tweaks, polling, sound_modes, system_tools

_meter = None
_meter_lock = threading.Lock()


def close_meter():
    global _meter
    if _meter is not None:
        w, _meter = _meter, None
        try:
            w.destroy()
        except Exception:
            pass


def meter_values():
    g = hw.gpu() or {}
    live = tweaks.fps_live() if lanes.ON_MODE[0] else None
    fps = (live or {}).get("avg_fps")
    return [f"{fps:.0f}" if fps else "—", f"{1000/fps:.1f} ms" if fps else "Waiting for game",
            f"{psutil.cpu_percent():.0f}%", f"{psutil.virtual_memory().percent:.0f}%",
            f"{g['load']:.0f}%" if g.get("load") is not None else "—",
            f"{g['temp']} °C" if g.get("temp") is not None else "—"]


def meter_loop(w):
    if not w.events.loaded.wait(12):
        if _meter is w:
            close_meter()
        return
    while _meter is w:
        try:
            w.evaluate_js("draw("+json.dumps(meter_values())+")")
        except Exception:
            break
        time.sleep(1)


class Controls:
    def performance_window(self):
        import webview
        global _meter
        with _meter_lock:
            if _meter:
                _meter.show()
                return
            w=webview.create_window("Lanes performance",html="""<!doctype html><meta charset=utf-8>
<style>body{color:#edf3ff;background:#121a26;font:14px Segoe UI;margin:14px}main{display:grid;grid-template-columns:1fr 1fr;gap:12px}span{display:block;font-size:11px;color:#abc1de}b{font-size:18px;font-weight:500}b:first-child{color:#69e7ca}small{display:block;margin-top:12px;color:#abc1de}</style>
<main></main><small>Game averages from PresentMon · system readings every second</small>
<script>function draw(v){let m=document.querySelector("main");m.replaceChildren();["FPS","Frame time","CPU","Memory","GPU","GPU temperature"].forEach((k,i)=>{let b=document.createElement("b"),s=document.createElement("span");s.textContent=k;b.append(s,String(v[i]));m.append(b)})}draw(Array(6).fill("—"))</script>""",
                width=330,height=295,min_size=(310,275),on_top=True,background_color="#121a26")
            def closed():
                global _meter
                if _meter is w:
                    _meter=None
            _meter=w
            w.events.closed += closed
            threading.Thread(target=meter_loop,args=(w,),daemon=True).start()

    def polling_rate(self,hz=None,undo=False):
        return polling.rate(hz,undo)

    def audio_devices(self):
        return sound_modes.status()

    def audio_save(self,mode,out,mic,vol,gain=None,calls=False,ceiling=None,mic_mute=sound_modes.MUTE_UNSPECIFIED):
        sound_modes.save(mode,out,mic,vol,gain,calls,ceiling,mic_mute)

    def audio_retry(self):
        if lanes.ON_MODE[0]:
            raise ValueError("Deactivate the mode before restoring audio.")
        sound_modes.switch(None,None)

    def microphone_peak(self):
        return sound_modes.peak()

    def meeting210_status(self):
        import meeting210
        return meeting210.status()

    def meeting210_connection(self):
        import meeting210
        return meeting210.connection()

    def connection(self,host):
        return system_tools.network(host)

    def connection_history(self):
        return store.get("connection_samples",[])

    def dns_flush(self):
        return system_tools.clear_dns()

    def power_options(self):
        return system_tools.plans()

    def power_save(self,mode,plan):
        return system_tools.save_plan(mode,plan)

    def platform_sensors(self):
        import machine
        import local_tools
        detected=local_tools.sensors()
        unit=machine.identify()
        if not unit["laptop"] or unit["maker"] != "Lenovo":
            return detected
        try:
            raw=system_tools.legion()
        except (RuntimeError,OSError):
            raw=(tweaks.admin("legion_read") or {}).get("values",{})
        return {**detected,**system_tools.readings(raw)}

    def protected_remove(self,app_id):
        import installed
        row=installed._find(str(app_id))
        if not row or installed.is_riot(row["name"],row["publisher"],row["folder"]) or row["noremove"]:
            return "App unavailable or protected."
        if not (tweaks.admin("checkpoint",wait=165) or {}).get("created"):
            return "No new restore point was verified. Nothing was removed. Check System Protection and Lanes admin access."
        return installed.uninstall(str(app_id))

    def sound_now(self, request):
        sound_modes.manual(request)
        return sound_modes.status()

    def sound_drivers(self):
        return system_tools.ps("""
$rows=@(Get-CimInstance Win32_PnPSignedDriver -Filter "DeviceClass='MEDIA'" | Where-Object DeviceName |
    Select-Object DeviceName,DriverVersion,DriverProviderName,IsSigned,InfName)
ConvertTo-Json -InputObject $rows -Compress
""")

    def vpn_site(self,key):
        import os
        urls={"webshare":"https://www.webshare.io/features/free-proxy",
              "policy":"https://www.vpngate.net/en/about_abuse.aspx",
              "guide":"https://www.vpngate.net/en/howto_sstp.aspx"}
        if key not in urls:
            raise ValueError("Unknown VPN resource.")
        os.startfile(urls[key])

    def vpn_relays(self):
        import vpn_relays
        return vpn_relays.profiles()

    def vpn_add(self,key):
        import vpn_public
        return vpn_public.add(key)

    def vpn_snapshot(self):
        import vpn_panel
        return vpn_panel.snapshot()

    def vpn_label(self,key,country,city,favorite,preferred):
        import vpn_panel
        return vpn_panel.label(key,country,city,favorite,preferred)

    def vpn_action(self,key,command):
        import vpn_panel
        return vpn_panel.action(key,command)

    def quick_open(self,key):
        import quick
        quick.native(key)

    def battery_saver(self,value=None,undo=False):
        import quick
        return quick.charge() if value is None and not undo else quick.set_saver(value,undo)

    def dashboard_status(self):
        import quick
        return quick.run(quick.dashboard_status())

    def radio_state(self,kind=None,enabled=None):
        import quick
        if kind=="bluetooth" and enabled is False:
            import endpoint_tools
            endpoint_tools.cancel_all()
        return quick.run(quick.radios(kind,enabled))

    def bluetooth_list(self):
        import quick
        import device_sessions
        return [dict(r,keep=device_sessions.active(r["id"])) for r in quick.run(quick.paired())]

    def bluetooth_remove(self,device):
        import quick
        import endpoint_tools
        endpoint_tools.cancel_all()
        self.bluetooth_keep(device,False)
        return quick.run(quick.paired(device))

    def wifi_list(self):
        import quick
        return quick.wifi()

    def wifi_connect(self,profile):
        import quick
        return quick.connect(profile)

    def connected_devices(self, include_other=False):
        # Keep the quick hardware list compact. Device Centre also groups vendor classes.
        if include_other is True:
            return system_tools.ps("""
$d=@(Get-CimInstance Win32_PnPEntity -Filter 'Present=True' |
 Where-Object { $_.Name } | Sort-Object PNPClass,Name |
 Select-Object PNPClass,Name,Status,ConfigManagerErrorCode)
ConvertTo-Json -InputObject $d -Compress
""")
        return system_tools.ps("""
$d=@(Get-CimInstance Win32_PnPEntity -Filter 'Present=True' |
 Where-Object { $_.PNPClass -in 'Bluetooth','Mouse','Keyboard','Monitor','AudioEndpoint','Printer','PrintQueue','Camera','Image','WPD','DiskDrive' -and $_.Name } |
 Sort-Object PNPClass,Name -Unique | Select-Object PNPClass,Name,Status,ConfigManagerErrorCode)
ConvertTo-Json -InputObject $d -Compress
""")

    def devices210_read(self, section):
        import devices210
        return devices210.read(section, lambda: self.connected_devices(include_other=True))


    def device_choices220(self):
        try:
            import device_events220
        except ModuleNotFoundError as exc:
            if exc.name != "device_events220":
                raise
            raise RuntimeError("Windows device discovery is unavailable.") from None
        return device_events220.choices()


    def playback(self, action=None, expected=None):
        import quick
        return quick.run(quick.media(action,expected))

    def playback_art(self, source):
        import quick
        return quick.run(quick.media_art(source))

    def mix_apps(self):
        return sound_modes.session_levels()

    def mix_save(self,mode,name,level):
        sound_modes.save_level(mode,name,level)

    def link_details(self):
        import local_tools
        return local_tools.adapters()

    def server_book(self,label=None,host=None,remove=False):
        import local_tools
        if label is None:
            return store.get("server_book",{})
        return local_tools.remember(label,host,remove)

    def inspect_leftovers(self):
        import local_tools
        return local_tools.leftovers()

    def install_display(self,update_id,revision):
        import local_tools,sys
        local_tools.driver_request(update_id,revision)
        current=store.get("checkup_updates") or {}
        if not any(row.get("uid")==update_id and row.get("revision")==revision and row.get("display")
                   for row in current.get("updates",[])):
            return "Refresh Windows Update and select the driver again."
        if lanes.ACTIVE:
            return "Stop the active mode and close games before updating graphics."
        exe,params,cwd=tweaks.elevate_target("--display-update",str(update_id),str(revision))
        r=ctypes.windll.shell32.ShellExecuteW(None,"runas",exe,params,cwd,1)
        return "Windows did not start the driver setup." if r<=32 else "Follow Windows prompts. Check again when setup finishes."

    def gpu_choose(self):
        import graphics_pref
        path=self._open_exe("Select the game or app")
        return graphics_pref.preference(path) if path else None

    def gpu_save(self,path,number=None,undo=False):
        import graphics_pref
        return graphics_pref.preference(path,number,undo)

    def device_lights(self,key=None,color=None):
        import device_sessions as d
        if color is not None:
            import mouse_guard
            mouse_guard.check()
        return d.request(d.lighting,key,color)

    def bluetooth_keep(self,key,enable):
        import device_sessions as d
        return d.request(d.reconnect,key,enable)

    def privacy_report(self):
        import local_tools
        return local_tools.privacy_report()

    def privacy210_snapshot(self):
        import privacy210
        return privacy210.snapshot()

    def privacy210_open_settings(self, section):
        import privacy210
        return privacy210.open_settings(section)

    def compare_paths(self):
        import path_check
        return path_check.compare()

    def observe_path(self):
        import path_check
        return path_check.observe()

    def observe_gateway(self):
        import path_check
        return path_check.observe_gateway()

    def check_failover(self,start=False):
        import failover
        return failover.offer(start is True)

    def input_options(self,key=None,value=None,undo=False):
        import input_panel
        return input_panel.settings(key,value,undo)

    def mouse_snapshot(self,expected,slot,compare=False):
        import input_panel
        return input_panel.snapshot(expected,slot,compare)

    def onboard_profiles(self,expected=None,mode=None,slot=None,undo=False):
        import input_panel
        return input_panel.onboard(expected,mode,slot,undo)

    def thermal_panel(self,open_panel=False):
        import thermal_panel
        if open_panel is True:
            thermal_panel.launch()
        return thermal_panel.supported()

    def video_memory(self):
        return lanes.video_free()

    def startup_leftovers(self,token=None):
        import local_tools
        return local_tools.startup_leftovers(token)

    def playback_eq(self,mode,action,gains=None,mix="stereo"):
        import mode_eq
        return mode_eq.configure(mode,action,gains,mix)

    def eq_profile(self,mode,values=None):
        if mode not in lanes.profiles():
            raise ValueError("Select an existing mode.")
        profiles=store.get("eq_previews",{})
        if values is not None:
            if type(values) is not list or len(values)!=10 or any(type(x) is not int or not -12<=x<=12 for x in values):
                raise ValueError("Select ten EQ band gains between -12 and +12 dB.")
            profiles[mode]=values
            store.put("eq_previews",profiles)
        return profiles.get(mode,[0]*10)

    def keep_awake(self,minutes=None,screen=False):
        import pc_platform
        return pc_platform.awake.update(minutes,screen)

    def power_details(self):
        import power_policy
        return power_policy.snapshot()

    def power_limits(self,mode,values):
        import power_policy
        power_policy.save(mode,values)

    def fan_design(self,mode,action,points=None):
        import fan_design
        return fan_design.design(mode,action,points)

    def battery_flow(self):
        import power_policy
        return power_policy.battery_details()

    def charge_reminder(self,level):
        import power_policy
        return power_policy.set_alert(level)

    def charging_app(self,launch=False):
        import power_policy
        return power_policy.vantage(launch is True)

    def auto_saver(self,enabled):
        if type(enabled) is not bool:
            raise ValueError("Choose on or off.")
        store.put("unplug_saver",enabled)

    def classic_audio(self,key=None,action=None):
        import endpoint_tools
        return endpoint_tools.bluetooth(key,action)

    def speaker_tone(self,device=None,band=None,value=None,undo=False,expected=None):
        import endpoint_tools
        return endpoint_tools.tone(device,band,value,undo,expected)

    def gpu_cards(self):
        import graphics_cards
        return graphics_cards.readings(True)

    def game_rule(self,path,preset):
        import graphics_pref
        return graphics_pref.rule(path,preset)

    def game_rules(self,remove=None):
        import graphics_pref
        with graphics_pref._lock:
            rules=store.get("game_rules",{})
            if remove in rules:
                del rules[remove]
                store.put("game_rules",rules)
            return rules

    def stale_tasks(self,selected=None):
        import task_cleanup
        return task_cleanup.manage(selected)

    def desktop_rule(self,mode,expected,dpi=None,hz=None):
        import mode_devices
        return mode_devices.desktop(mode,expected,dpi,hz)

    def mode_summary(self,name):
        profile=lanes.profiles().get(name)
        if profile is None:
            raise ValueError("Choose an existing activity.")
        mouse=store.get("slot_rules",{}).get(name) or {}
        audio=store.get("sound_profiles",{}).get(name) or {}
        plan=profile.get("power_plan")
        plan_name="Mode default"
        if plan:
            try:
                plan_name=tweaks.power_plans().get(plan,"Saved plan unavailable")
            except Exception:
                plan_name="Saved plan · status unavailable"
        endpoints={}
        if audio.get("input") or audio.get("output"):
            try:
                with sound_modes.audio() as api:
                    endpoints={d["id"]:d["name"] for d in sound_modes.devices(api)}
            except Exception:
                pass
        def device(key):
            if not audio.get(key):
                return "Keep current device"
            return endpoints.get(audio[key],"Saved device unavailable")
        mouse_text="No activity rule"
        if mouse.get("desktop"):
            mouse_text=f'{mouse["dpi"]} DPI · {mouse["hz"]} Hz'
        elif mouse.get("slot"):
            mouse_text=f'Onboard slot {mouse["slot"]}'
        return {"Power plan":plan_name,"Power overrides":len(profile.get("power_policy") or {}),
                "Mouse":mouse_text,"Audio output":device("output"),"Microphone":device("input"),
                "Output volume":str(audio["volume"])+"%" if audio.get("volume") is not None else "Keep current level"}

    def profiles220_state(self, mode=None):
        import profiles220
        try:
            return profiles220.state(mode)
        except profiles220.Problem as exc:
            return {"error": str(exc)}

    def profiles220_edit(self, mode, revision, changes, approve=False):
        import profiles220
        try:
            if type(approve) is not bool:
                raise profiles220.Problem(profiles220.INVALID)
            return profiles220.edit(mode, revision, changes, save=approve,
                                    activation_lock=getattr(self, "_activation_lock", None))
        except profiles220.Problem as exc:
            return {"error": str(exc)}

    def slot_rules(self,mode=None,slot=None,expected=None):
        import mode_devices
        return mode_devices.rules(mode,slot,expected)

    def slot_restore(self):
        import mode_devices
        return mode_devices.retry()

    def export_equalizer(self,gains,mix="stereo"):
        import mode_devices
        return mode_devices.export_eq(gains,mix)

    def recent_access(self):
        import local_tools
        return local_tools.recent_access()

    def hardware_effects(self,token=None,expected=None,undo=False):
        import endpoint_tools
        return endpoint_tools.effects(token,expected,undo)

    def nvidia_limit(self,path,expected=None,limit=None,undo=False):
        import nvidia_caps
        try:
            return nvidia_caps.control(path,expected,limit,undo)
        except (OSError,AttributeError):
            raise ValueError("NVIDIA driver profiles unavailable.")

    def quick_mixer(self,key=None,before=None,target=None):
        return sound_modes.quick_sessions(key,before,target)

    def tray_autohide(self,expected=None):
        import quick
        return quick.taskbar(expected)

    def delete_disabled_task(self,selected):
        import task_cleanup
        return task_cleanup.remove_disabled(selected)

    # --- 1.41 Hardware controls ----------------------------------------------
    def hardware_summary(self):
        import hardware_controls
        return hardware_controls.summary()

    def charge_mode(self,target=None,undo=False):
        import hardware_controls
        return hardware_controls.set_charge_mode(target,undo) if (target is not None or undo) else hardware_controls.charge_state()

    def gpu_switch(self,igpu=None,gsync=None,undo=False):
        import hardware_controls
        return hardware_controls.set_gpu_switch(igpu,gsync,undo) if (igpu is not None or gsync is not None or undo) else hardware_controls.gpu_switch_state()

    def keyboard_light_level(self,level=None,undo=False):
        import hardware_controls
        return hardware_controls.keyboard_lighting(level,undo)

    def ec_switches(self,name=None,target=None):
        import hardware_controls
        return hardware_controls.hardware_switches(name,target)

    def fan_mode(self,target=None,undo=False):
        import hardware_controls
        return hardware_controls.set_fan_mode(target,undo) if (target is not None or undo) else hardware_controls.fan_curve_state()

    def apply_fan_curve(self,points=None,undo=False,expected=None):
        import hardware_controls
        return hardware_controls.apply_legion_fan_curve(points,undo,expected)

    def desktop_gpu_fan(self,percent=None,undo=False):
        import hardware_controls
        return hardware_controls.desktop_gpu_fan(percent,undo)

    # --- 1.42 Mouse & keyboard programming -----------------------------------
    def mouse_write_slot(self,slot,expected,dpi_steps=None,active_dpi=None,hz=None):
        import mouse_prog
        return mouse_prog.write_onboard_slot(slot,expected,dpi_steps=dpi_steps,active_dpi=active_dpi,hz=hz)

    def mouse_restore_slot(self,expected):
        import mouse_prog
        return mouse_prog.restore_onboard_backup(expected)

    def mouse_buttons(self,cid=None,target=None,undo=False,expected=None):
        import mouse_prog
        if cid is None and not undo:
            return mouse_prog.list_remappable_buttons()
        if not isinstance(expected,dict):
            raise ValueError("Read the mouse buttons before changing a mapping.")
        return mouse_prog.remap_button(cid,target,undo,expected)

    def lanes_macros(self,name=None,steps=None,delete=False):
        import mouse_prog
        return mouse_prog.macros(name,steps,delete)

    def preview_lanes_macro(self,raw):
        import mouse_prog
        return mouse_prog.preview_macro(raw)

    def cancel_lanes_macro(self):
        import mouse_prog
        return mouse_prog.cancel_macro()

    def run_lanes_macro(self,name):
        return self._run_lanes_macro(name,self.playback)

    def _run_lanes_macro(self,name,playback):
        import mouse_prog
        def step(act):
            if act in ("show","quick"):
                page=getattr(self,"_page",None)
                if page:
                    page.show()
                    if act=="quick": page.send("window.openQuick()")
            elif act in ("media","next","previous"):
                player=playback()
                if not player.get("available"):
                    raise ValueError("No active media player.")
                action=("pause" if player["playing"] else "play") if act=="media" else act
                playback(action,player["source"])
            elif act=="meter":
                self.performance_window()
            elif act.startswith("mode:"):
                self.activate(act.split(":",1)[1])
            elif act=="off":
                self.activate(None)
        return mouse_prog.run_macro(name,step)

    def rgb_mode_profiles(self,mode=None,device_key=None,color=None):
        import mouse_prog
        return mouse_prog.rgb_profiles(mode,device_key,color)

    # --- 1.43 System-wide audio processing -----------------------------------
    def audio_dsp_status(self):
        import audio_dsp
        return dict(audio_dsp.status(),windows_spatial=audio_dsp.windows_spatial_encoders())

    def audio_dsp_attach(self,kind="playback",enable=True):
        import audio_dsp
        return audio_dsp.attach_include(kind,enable)

    def audio_dsp_playback(self,gains,mix="stereo",spatial="off"):
        import audio_dsp
        return audio_dsp.apply_playback_dsp(gains,mix,spatial)

    def audio_dsp_capture(self,mode="off",preamp_db=0):
        import audio_dsp
        return audio_dsp.apply_capture_dsp(mode,preamp_db)

    # --- 1.44 GPU optimization & monitoring ----------------------------------
    def nvidia_game_tune(self,path,setting=None,value=None,undo=False):
        import gpu_vendors
        return gpu_vendors.nvidia_game_tuning(path,setting,value,undo)

    def gpu_vendors_overview(self):
        import gpu_vendors
        return gpu_vendors.vendor_overview()

    def driver_baseline(self):
        import gpu_vendors
        return gpu_vendors.driver_snapshot()

    def driver_verify(self,before):
        import gpu_vendors
        return gpu_vendors.verify_driver_update(before)

    # --- 1.45 Native Windows tray controls & orphan service cleanup ----------
    def native_tray_state(self):
        import native_tray
        return native_tray.tray_capabilities()

    def native_power_mode(self,mode=None,undo=False):
        import native_tray
        return native_tray.power_mode(mode,undo)

    def native_theme(self,theme=None,undo=False):
        import native_tray
        return native_tray.windows_theme(theme,undo)

    def native_refresh_rate(self,hz=None,undo=False,keep=None):
        import lanes, native_tray
        if hz is not None and not lanes._watched():
            lanes.spawn_watcher()  # the engine is stopped: a Lanes killed now still gives the old rate back
        return native_tray.refresh_rate(hz,undo,keep)

    def native_dnd(self,enable=None):
        import native_tray
        return native_tray.dnd_control(enable)

    def orphan_services(self,remove_token=None):
        import service_cleanup
        return service_cleanup.remove_orphan(remove_token) if remove_token is not None else service_cleanup.scan()

    # --- 1.46 AI resource management -----------------------------------------
    def ai_providers(self,check_cli=False):
        import ai_manager
        return ai_manager.verify_providers(check_cli)

    def ai_vram_budget(self):
        import ai_manager
        return ai_manager.vram_budget()

    def ai_unload_ollama(self,model_name):
        import ai_manager
        return ai_manager.unload_ollama_model(model_name)

    def ai_recommend_gguf(self,model_gb,total_layers=32,adapter_identity=None,headroom_gb=1.5):
        import ai_manager
        return ai_manager.recommend_gguf_placement(model_gb,total_layers,adapter_identity,headroom_gb)
