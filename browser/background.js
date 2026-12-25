// Right-click "Download with Lanes". Nothing is read or sent until you choose it, and it goes only to Lanes on this PC.
const HOST = "com.lanes.link", MENU = "lanes";
const browserName = () => navigator.userAgent.includes("Firefox/") ? "Firefox" : navigator.userAgent.includes("Edg/") ? "Edge" : navigator.brave ? "Brave" : "Chrome";

chrome.runtime.onInstalled.addListener(() => chrome.contextMenus.removeAll(() =>
  chrome.contextMenus.create({ id: MENU, title: "Download with Lanes", contexts: ["page", "link", "image", "video", "audio", "frame"] })));

function say(ok, text) {
  chrome.action.setBadgeBackgroundColor({ color: ok ? "#2456d6" : "#b3261e" });
  chrome.action.setBadgeText({ text: ok ? "✓" : "!" });
  chrome.action.setTitle({ title: text });
  setTimeout(() => chrome.action.setBadgeText({ text: "" }), ok ? 3000 : 12000);
}
async function send(url, page) {
  if (!/^https?:/i.test(url || "")) return say(false, "Lanes can only download from web pages.");
  try {
    const r = await chrome.runtime.sendNativeMessage(HOST, { url, page: /^https?:/i.test(page || "") ? page : "", browser: browserName() });
    say(r.ok, r.text);
    return r;
  } catch { say(false, "Open Lanes and turn on the browser button in its Settings."); }
}
// a link wins over the picture on it; a video that streams has no address of its own, so its page goes instead
function pick(info, tab) {
  const page = info.pageUrl || tab?.url || "", web = u => /^https?:/i.test(u || "") ? u : "";
  return [web(info.linkUrl) || web(info.srcUrl) || page, page];
}
chrome.contextMenus.onClicked.addListener((info, tab) => send(...pick(info, tab)));
chrome.action.onClicked.addListener(tab => send(tab.url, tab.url));
