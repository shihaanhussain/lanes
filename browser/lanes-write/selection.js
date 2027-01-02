"use strict";
(() => {
  // Chrome serializes this function for its isolated world. Keep it self-contained.
  function readPageSelection() {
    const privateArea = "input, textarea, select, form, [contenteditable], [role~=textbox i], [role~=searchbox i], [data-private], [data-sensitive], [autocomplete], [aria-secret=true i]";
    function blocked(element) {
      return !element || element.isContentEditable || element.closest(privateArea) ||
        element.shadowRoot || element.getRootNode() !== document;
    }
    if (document.designMode === "on" || blocked(document.activeElement)) return "";
    const selection = document.getSelection();
    if (!selection || selection.isCollapsed || selection.rangeCount !== 1) return "";
    const range = selection.getRangeAt(0);
    const element = node => node.nodeType === 1 ? node : node.parentElement;
    if (blocked(element(range.startContainer)) || blocked(element(range.endContainer))) return "";
    // A selection can span a form even when both endpoints are ordinary paragraphs.
    const root = element(range.commonAncestorContainer);
    if (blocked(root)) return "";
    if (range.commonAncestorContainer.nodeType === 1) {
      for (const field of root.querySelectorAll(privateArea)) {
        if (range.intersectsNode(field)) return "";
      }
    }
    const raw = selection.toString();
    // Even all-CRLF input cannot fit if it is over twice the editor limit.
    if (raw.length > 72000) return "";
    const text = raw.replace(/\r\n?/g, "\n");
    return text.length <= 36000 ? text : "";
  }

  // Called only by the popup's explicit import button. No listeners on web pages.
  async function selectedText() {
    try {
      const [tab] = await chrome.tabs.query({active:true, currentWindow:true});
      if (!Number.isInteger(tab?.id)) return "";
      const [frame] = await chrome.scripting.executeScript({
        target:{tabId:tab.id}, func:readPageSelection
      });
      return frame?.frameId === 0 && typeof frame.result === "string" &&
        frame.result.length <= 36000 ? frame.result : "";
    } catch {
      // Restricted pages, lost grants and closed tabs do not expose page details.
      return "";
    }
  }

  window.LanesSelection = Object.freeze({selectedText});
})();
