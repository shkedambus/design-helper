function highlightArea() {
  const checked = document.querySelector('input[name="area"]:checked');
  document.querySelectorAll("polygon.area").forEach((p) => {
    p.classList.toggle("selected", !!checked && p.dataset.value === checked.value);
  });
}

document.addEventListener("click", (event) => {
  const area = event.target.closest("polygon.area");
  if (!area) return;
  const input = document.querySelector(`input[name="area"][value="${area.dataset.value}"]`);
  if (input) {
    input.checked = true;
    highlightArea();
  }
});

document.addEventListener("change", (event) => {
  if (event.target.name === "area") highlightArea();
});

document.addEventListener("DOMContentLoaded", highlightArea);
