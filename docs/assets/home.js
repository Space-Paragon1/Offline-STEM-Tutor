// Offers the installer for the visitor's system, and plays the demo only when asked.
// Without JavaScript, the page has the same links.
(() => {
  const agent = navigator.userAgent;
  const phone =
    /Android|iPhone|iPad|Mobile/.test(agent) || (/Mac/.test(agent) && navigator.maxTouchPoints > 1);
  const system = phone
    ? null
    : /Windows/.test(agent)
      ? "windows"
      : /Mac/.test(agent)
        ? "mac"
        : /Linux|X11/.test(agent)
          ? "linux"
          : null;
  const choice = system && document.querySelector(`[data-system="${system}"]`);
  const button = document.getElementById("download-button");
  if (choice && button) {
    const link = choice.querySelector("a");
    choice.classList.add("home-yours");
    // A .deb suits only some kinds of Linux, and only newer Macs work: let people see that first.
    if (system === "windows") button.href = link.href;
    button.textContent = `Download for ${link.textContent}`;
  }

  const demo = document.getElementById("demo");
  const play = document.getElementById("demo-button");
  if (demo && play) {
    const label = play.textContent;
    let playing = false;
    const toggle = (event) => {
      event.preventDefault();
      playing = !playing;
      demo.src = playing ? demo.dataset.moving : demo.dataset.still;
      play.textContent = playing ? "Stop the demo" : label;
    };
    play.hidden = false;
    play.addEventListener("click", toggle);
    demo.parentElement.addEventListener("click", toggle);
  }
})();
