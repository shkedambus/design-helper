function highlightArea() {
  const checked = document.querySelector('input[name="area"]:checked');
  document.querySelectorAll("polygon.area").forEach((p) => {
    p.classList.toggle("selected", !!checked && p.dataset.value === checked.value);
  });
}

function parseMm(value) {
  const number = parseFloat(value.trim().replace(",", "."));
  return Number.isFinite(number) && number > 0 ? number : null;
}

function formatMm(value) {
  return String(Math.round(value * 10) / 10).replace(".", ",");
}

// Новая область — новый размер по умолчанию: 20 мм, но не больше области (считает сервер).
function selectArea(input) {
  input.checked = true;
  highlightArea();
  const width = document.querySelector('input[name="width"]');
  const height = document.querySelector('input[name="height"]');
  if (width && height && input.dataset.width) {
    width.value = input.dataset.width;
    height.value = input.dataset.height;
  }
}

document.addEventListener("click", (event) => {
  const area = event.target.closest("polygon.area");
  if (!area) return;
  const input = document.querySelector(`input[name="area"][value="${area.dataset.value}"]`);
  if (input) selectArea(input);
});

document.addEventListener("change", (event) => {
  if (event.target.name === "area") selectArea(event.target);
});

// Пропорции щита фиксированы: правка одной стороны пересчитывает другую.
document.addEventListener("input", (event) => {
  const name = event.target.name;
  if (name !== "width" && name !== "height") return;
  const aspect = parseFloat(event.target.form?.dataset.aspect);
  const value = parseMm(event.target.value);
  if (!Number.isFinite(aspect) || value === null) return;
  const other = event.target.form.querySelector(`input[name="${name === "width" ? "height" : "width"}"]`);
  other.value = formatMm(name === "width" ? value / aspect : value * aspect);
});

document.addEventListener("DOMContentLoaded", highlightArea);
