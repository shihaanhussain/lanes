// Stand-in for the Lanes bridge. No network or storage.
function demoSpeed() {
  const examples = [
    [14,2.1,412.36,48.21,74,38,0,"Home","C"], [13.2,1.4,437.03,49.1,22,14,0,"Clean","A"],
    [14.1,3.4,405.77,47.3,81,49,0,"Home","C"], [12.7,1.2,441.4,50.02,3,4,0,"Clean","A+"],
    [19.4,7.2,298.1,44.44,46,31,.5,"Provider","B"], [16.9,11.4,355.66,41.2,147,434,1,"Both","F"]
  ];
  const log = examples.map(([ping,jitter,down,up,down_lag,up_lag,loss,hint,grade],i) => {
    const added = Math.max(down_lag,up_lag), level = (good,fair) =>
      added < good ? ["Good",""] : [added < fair ? "Fair":"Poor","lag "+added+" ms"];
    return {t:new Date(2026,11,26-i*2,21-i,40-i).getTime()/1000,ping,jitter,down,up,down_lag,up_lag,loss,hint,grade,
      seconds:8,loaded:ping+down_lag,up_loaded:ping+up_lag,down_p95:ping+down_lag+12,up_p95:ping+up_lag+9,
      down_max:ping+down_lag+21,up_max:ping+up_lag+14,down_mb:down,up_mb:up,used:down+up,down_loss:loss,up_loss:loss,
      ratings:{"4K":["Good",""],Calls:level(60,150),Games:level(30,60),Remote:level(30,80)}};
  });
  const state = {log, running:false, error:"", link:"Wi-Fi",protocol:"HTTP/1.1 · TLS 1.3",profile:{}};
  let start;
  return {
    state,
    speed_start(seconds,lag,privateMode,limit) {
      if (state.game) return "A game is on. Test after you finish playing.";
      start = Date.now();
      Object.assign(state, {running:true,stopped:false,error:"",lag,seconds:lag?12:seconds,limit,
        profile:privateMode ? {} : {provider:"Example ISP",ip:"192.0.2.1",place:"Testville"}});
      return "";
    },
    speed_state() {
      if (state.running) {
        const elapsed = state.simulated ?? (Date.now()-start)/1000, n = state.seconds;
        Object.assign(state, {phase:elapsed < 1 ? "ping" : elapsed < n+1 ? "down":"up",
          elapsed:Math.max(0,(elapsed-1)%n), progress:Math.min(100,Math.round(100*elapsed/(2*n+1))),
          ping:14,jitter:2.1,loss:0,now:elapsed<n+1?398.12:46.31,down:elapsed<n+1?null:412.36,
          down_live:elapsed<1?null:84.6,up_live:elapsed<n+1?null:52});
        if (elapsed >= 2*n+1) {
          state.running = false;
          log.unshift({...log[0], t:Date.now()/1000,seconds:n,lag:state.lag});
          log.splice(200);
        }
      }
      return structuredClone(state);
    },
    speed_stop() { Object.assign(state,{running:false,stopped:true}); },
    speed_delete(t) { const i=log.findIndex(x=>x.t===t); if (i>=0) log.splice(i,1); },
    speed_export(kind) { state.exported=kind; return log.length; }
  };
}
