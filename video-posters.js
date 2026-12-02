for (const poster of document.querySelectorAll(".traffic-video-poster")) {
  poster.addEventListener("click", () => {
    const player = document.createElement("iframe");
    player.className = "traffic-video-player";
    player.title = "Feux tricolores adaptatifs coordonnés à l’échelle d’une ville";
    player.allow = "autoplay; encrypted-media; picture-in-picture; fullscreen";
    player.allowFullscreen = true;
    player.src = "https://www.youtube-nocookie.com/embed/W1xaCbhY2cA?autoplay=1&playsinline=1";
    poster.replaceWith(player);
    player.focus();
  });
}