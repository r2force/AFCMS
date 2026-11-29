export function mount(root, props) {
  if (props.images.length < 2) return;
  const images = [...root.querySelectorAll("img")];
  const next = root.querySelector("button");
  let current = 0;
  function advance() {
    images[current].hidden = true;
    current = (current + 1) % images.length;
    images[current].hidden = false;
  }
  next.hidden = false;
  next.addEventListener("click", advance);
  return () => next.removeEventListener("click", advance);
}
