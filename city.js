"use strict";
const heroVideo = document.getElementById("hero-video");
const motion = document.getElementById("hero-motion");
function setPlayback(enabled) {
  if (enabled) heroVideo.src = heroVideo.dataset.src;
  else heroVideo.removeAttribute("src");
  motion.textContent = enabled ? "Arrêter la vidéo de fond" : "Lire la vidéo de fond";
}
motion.hidden = false;
motion.addEventListener("click", () => setPlayback(!heroVideo.hasAttribute("src")));
setPlayback(!heroVideo.hasAttribute('data-poster-first') && !matchMedia("(prefers-reduced-motion: reduce)").matches);

const dialog = document.getElementById("image-dialog");
const expanded = document.getElementById("image-expanded");
for (const link of document.querySelectorAll("[data-zoom]")) {
  link.addEventListener("click", event => {
    if (typeof dialog.showModal !== "function") return;
    event.preventDefault();
    expanded.src = link.href;
    expanded.alt = link.querySelector("img").alt;
    dialog.showModal();
  });
}
document.getElementById("image-close").addEventListener("click", () => dialog.close());
dialog.addEventListener("click", event => { if (event.target === dialog) dialog.close(); });
