"use strict";
// What rides on the next message of a chat: pictures, a video and text files picked with +, pasted or dropped on
// the chat, and pages from the app's browser, shown in a tray above the text until sent. A file that cannot go says why in
// one line. The composer (chatcompose.js) makes one of these per chat view.
window.paAttach = (() => {
  const { I, el, svg, iconButton } = window.paKit;
  const { LIMITS, PICTURES, TEXT_KINDS, extOf, base64Of, sendable } = window.paKit.files;
  // What the file picker offers.
  const ACCEPT = [...PICTURES, "video/*", ...[...TEXT_KINDS].map((kind) => `.${kind}`)].join(",");

  function sizeOf(bytes) {
    if (bytes < 1024) return `${bytes} B`;
    return bytes < 1048576 ? `${Math.round(bytes / 1024)} KB` : `${(bytes / 1048576).toFixed(1)} MB`;
  }
  // A video's length as a chip and a sent message show it.
  function lengthOf(seconds) {
    return `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;
  }
  // A video as it is sent: its length and pictures of it at even steps, each from the middle of its stretch. A
  // file the player cannot play, or one with no length (a recording never closed), throws. Pictures, since a chat
  // model takes pictures and few take video; its sound does not go.
  async function framesOf(file) {
    const video = document.createElement("video");
    const source = URL.createObjectURL(file);
    const step = (name, start) =>
      new Promise((done, fail) => {
        video.addEventListener(name, done, { once: true });
        video.addEventListener("error", () => fail(new Error("unreadable")), { once: true });
        start();
      });
    try {
      video.muted = true;
      video.preload = "auto";
      await step("loadeddata", () => (video.src = source));
      const seconds = video.duration;
      if (!Number.isFinite(seconds) || !seconds || !video.videoWidth) throw new Error("unreadable");
      const count = Math.min(LIMITS.frames, Math.max(1, Math.round(seconds)));
      const scale = Math.min(1, LIMITS.frameSide / Math.max(video.videoWidth, video.videoHeight));
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(video.videoWidth * scale));
      canvas.height = Math.max(1, Math.round(video.videoHeight * scale));
      const frames = [];
      for (let n = 0; n < count; n++) {
        // "seeked" says the position is reached, not that its picture is drawn: drawn at once, the canvas could
        // get the picture before it. requestVideoFrameCallback gives each picture presented with its time in the
        // video: the wait ends on the one in this stretch (asked for before the seek so it is not missed). A seek
        // that presents none ends after 250 ms, the time Chromium waits before it renders an off-screen video's
        // pictures by itself (kBackgroundRenderingTimeoutMs, media/blink/video_frame_compositor.cc).
        const target = (seconds * (n + 0.5)) / count;
        const shown = new Promise((done) => {
          if (!video.requestVideoFrameCallback) return done();
          const next = () =>
            video.requestVideoFrameCallback((now, frame) =>
              Math.abs(frame.mediaTime - target) < seconds / count / 2 ? done() : next());
          next();
        });
        await step("seeked", () => (video.currentTime = target));
        await Promise.race([shown, new Promise((done) => setTimeout(done, 250))]);
        canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
        frames.push(await new Promise((done) => canvas.toBlob(done, "image/jpeg", 0.8)));
      }
      return { seconds, frames };
    } finally {
      video.removeAttribute("src");
      video.load();
      URL.revokeObjectURL(source);
    }
  }
  // Whether a file's bytes read as text, as app/welcome.py reads them: UTF-8, UTF-16 with its mark, or GB18030.
  function readsAsText(buffer) {
    const bytes = new Uint8Array(buffer);
    if ((bytes[0] === 0xff && bytes[1] === 0xfe) || (bytes[0] === 0xfe && bytes[1] === 0xff)) return true;
    for (const label of ["utf-8", "gb18030"]) {
      try {
        return !new TextDecoder(label, { fatal: true }).decode(bytes).includes("\0");
      } catch {
        // Not this one: the next.
      }
    }
    return false;
  }
  // An attachment as a message carried it to the service (chatsend.js send), as the tray held it.
  function asTaken({ kind, name, title, url, data, seconds, frames }) {
    if (kind === "page") return { kind, url, file: title || url, data: kind };
    const bytes = Uint8Array.from(atob(kind === "video" ? frames[0] : data), (c) => c.charCodeAt(0));
    const taken = { kind, file: name, size: bytes.length, url: kind === "file" ? "" : URL.createObjectURL(new Blob([bytes])), data };
    return kind === "video" ? { ...taken, seconds, frames, data: kind } : taken;
  }
  // A file's icon, name and size, as the tray and a sent message show it.
  function fileWords(item, say) {
    const icon = el("span", "att-icon");
    icon.append(svg(I.file));
    const words = el("span", "att-words");
    const size = el("span", "att-size", sizeOf(item.size));
    if (item.clipped) {
      size.textContent += ` · ${say("clipped")}`;
      size.title = say("clippedTip");
    }
    words.append(el("span", "att-name", item.file), size);
    const frag = document.createDocumentFragment();
    frag.append(icon, words);
    return frag;
  }

  // `env`: the tray, the composer's form, the line for a refusal and the text box; say(key) in the chat's words;
  // configured() whether the chat can send; changed() when what is attached or ready changed.
  function create(env) {
    const { say } = env;
    // { key, kind, file, size, url, data } each, data once it is ready; a video also { seconds, frames }.
    let items = [];
    let lastKey = 0;

    function add(files) {
      if (!env.configured() || !files.length) return;
      refuse("");
      for (const file of files) {
        if (items.length >= LIMITS.most) {
          refuse(say("refusedMany"));
          break;
        }
        const kind = PICTURES.has(file.type) ? "picture" : file.type.startsWith("video/") ? "video" : "file";
        const item = { key: ++lastKey, kind, file: file.name || "image.png", size: file.size, url: "", data: "" };
        const why =
          kind === "picture"
            ? file.size > LIMITS.picked && "refusedPictureSize"
            : kind === "video"
              ? items.some((other) => other.kind === "video") && "refusedVideoMany"
              : !TEXT_KINDS.has(extOf(item.file))
                ? "refusedType"
                : file.size > LIMITS.file && "refusedFileSize";
        if (why) {
          refuse(say(why).replace("{file}", item.file));
          continue;
        }
        items.push(item);
        (async () => {
          if (kind === "file") {
            if (!readsAsText(await file.arrayBuffer())) throw new Error("unreadable");
            item.data = await base64Of(file);
            return;
          }
          if (kind === "video") {
            const taken = await framesOf(file);
            item.seconds = taken.seconds;
            item.frames = await Promise.all(taken.frames.map(base64Of));
            item.size = taken.frames.reduce((sum, frame) => sum + frame.size, 0);
            item.url = URL.createObjectURL(taken.frames[0]);
            item.data = kind;
            return;
          }
          const picture = await sendable(file);
          item.size = picture.size;
          item.data = await base64Of(picture);
          item.url = URL.createObjectURL(picture);
        })()
          .catch(() => {
            remove(item);
            const why = { picture: "refusedPicture", video: "refusedVideo" }[kind] || "refusedUnreadable";
            refuse(say(why).replace("{file}", item.file));
          })
          .finally(paint);
      }
      paint();
      env.input.focus();
    }
    function remove(item) {
      items = items.filter((other) => other !== item);
      if (item.url && item.kind !== "page") URL.revokeObjectURL(item.url);
      paint();
    }
    // Something "+" adds that is no file: a page from the app's browser ({ kind: "page", url, title }).
    function addItem(item) {
      refuse("");
      if (items.length >= LIMITS.most) return refuse(say("refusedMany"));
      items.push({ ...item, key: ++lastKey, file: item.title || item.url, data: item.kind });
      paint();
      env.input.focus();
    }
    function paint() {
      env.tray.hidden = !items.length;
      env.form.classList.toggle("has-tray", items.length > 0);
      const chips = items.map((item) => {
        const chip = el("div", `att att-${item.kind}${item.data ? "" : " pa-shimmer"}`);
        chip.title = item.file;
        if (item.kind === "picture" || item.kind === "video") {
          chip.classList.add("att-picture");
          if (item.url) {
            const image = el("img");
            image.alt = item.file;
            image.src = item.url;
            chip.append(image);
          }
          if (item.seconds) chip.append(el("span", "att-length", lengthOf(item.seconds)));
        } else if (item.kind === "page") {
          chip.className = "att att-file att-page";
          chip.append(...window.paPlus.pageChip(item).childNodes);
        } else chip.append(fileWords(item, say));
        chip.append(iconButton("att-x", I.x, say("remove").replace("{file}", item.file), () => {
          remove(item);
          env.input.focus();
        }));
        return chip;
      });
      const row = el("div", "chat-tray-row");
      row.append(...chips);
      env.tray.replaceChildren(row);
      env.changed();
    }
    function refuse(text) {
      env.refused.hidden = !text;
      env.refused.replaceChildren();
      if (text)
        env.refused.append(svg(I.alert), el("span", "chat-refused-text", text),
          iconButton("chat-quote-x", I.x, say("dismiss"), () => refuse("")));
    }

    return {
      add,
      addItem,
      refuse,
      paint,
      get count() {
        return items.length;
      },
      // What was taken, put back in the empty tray as it was read (chatcompose.js restore).
      put(taken) {
        items = taken;
        paint();
      },
      // Every one read and ready to go.
      ready: () => items.every((item) => item.data),
      // What goes with the message being sent; the tray empties.
      take() {
        const taken = items;
        items = [];
        refuse("");
        paint();
        return taken;
      },
      drop() {
        for (const item of items) if (item.url) URL.revokeObjectURL(item.url);
      },
    };
  }

  return { create, asTaken, fileWords, lengthOf, ACCEPT };
})();
