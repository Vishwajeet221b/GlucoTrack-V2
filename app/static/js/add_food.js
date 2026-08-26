/* Add-food dialog: live search against the local food API plus a live preview.
 *
 * The dialog wraps a real HTML form posting to /entries, so if this script
 * never runs the user can still reach the same result from the food detail page.
 */
(function () {
  "use strict";

  const dialog = document.getElementById("add-food-dialog");
  if (!dialog) return;

  const form = dialog.querySelector("[data-testid='add-food-form']");
  const searchInput = dialog.querySelector("[data-food-search]");
  const resultsList = dialog.querySelector("[data-food-results]");
  const selectedBox = dialog.querySelector("[data-selected-food]");
  const selectedName = dialog.querySelector("[data-selected-name]");
  const selectedMeta = dialog.querySelector("[data-selected-meta]");
  const foodIdInput = dialog.querySelector("[data-add-food-id]");
  const mealInput = dialog.querySelector("[data-add-meal-input]");
  const mealLabel = dialog.querySelector("[data-add-meal-label]");
  const quantityInput = dialog.querySelector("[data-add-quantity]");
  const unitInput = dialog.querySelector("[data-add-unit]");
  const previewBox = dialog.querySelector("[data-add-preview]");
  const previewGrid = dialog.querySelector("[data-preview-grid]");
  const submitButton = dialog.querySelector("[data-add-submit]");

  const UNITS = {
    calories: "kcal",
    carbs_g: "g",
    protein_g: "g",
    fat_g: "g",
    sugar_g: "g",
    fiber_g: "g",
    sodium_mg: "mg",
  };
  const LABELS = {
    calories: "Calories",
    carbs_g: "Carbs",
    protein_g: "Protein",
    fat_g: "Fat",
    sugar_g: "Sugar",
    fiber_g: "Fibre",
    sodium_mg: "Sodium",
  };

  let selectedFood = null;

  function open(mealType, label) {
    mealInput.value = mealType;
    mealLabel.textContent = (label || mealType).toLowerCase();
    reset();
    if (typeof dialog.showModal === "function") {
      dialog.showModal();
    } else {
      dialog.setAttribute("open", "open");
    }
    window.setTimeout(function () {
      searchInput.focus();
    }, 20);
  }

  function reset() {
    selectedFood = null;
    foodIdInput.value = "";
    searchInput.value = "";
    resultsList.innerHTML = "";
    selectedBox.hidden = true;
    previewBox.hidden = true;
    submitButton.disabled = true;
  }

  function renderResults(items) {
    resultsList.innerHTML = "";
    if (!items.length) {
      const empty = document.createElement("li");
      empty.className = "search-result";
      empty.setAttribute("data-testid", "food-search-empty");
      empty.textContent = "No foods matched. Try a shorter word, or create a custom food.";
      resultsList.appendChild(empty);
      return;
    }
    items.forEach(function (food) {
      const item = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.className = "search-result";
      button.setAttribute("data-food-id", food.id);
      button.setAttribute("data-testid", "food-option-" + food.id);
      button.innerHTML =
        '<span class="search-result__name"></span><span class="search-result__meta"></span>';
      button.querySelector(".search-result__name").textContent = food.name;
      button.querySelector(".search-result__meta").textContent =
        food.category +
        " · " +
        food.serving_description +
        " = " +
        food.serving_size_g +
        " g · " +
        Math.round(food.per_serving.calories) +
        " kcal, " +
        food.per_serving.carbs_g +
        " g carbs";
      button.addEventListener("click", function () {
        select(food);
      });
      item.appendChild(button);
      resultsList.appendChild(item);
    });
  }

  function select(food) {
    selectedFood = food;
    foodIdInput.value = food.id;
    selectedName.textContent = food.name;
    selectedMeta.textContent =
      food.category + " · 1 serving = " + food.serving_description + " (" + food.serving_size_g + " g)";
    selectedBox.hidden = false;
    submitButton.disabled = false;
    resultsList.innerHTML = "";
    searchInput.value = food.name;
    refreshPreview();
    quantityInput.focus();
    quantityInput.select();
  }

  const runSearch = window.GlucoTrack.debounce(async function () {
    const term = searchInput.value.trim();
    if (term.length < 2) {
      resultsList.innerHTML = "";
      return;
    }
    try {
      const data = await window.GlucoTrack.apiGet(
        "/api/v1/foods?per_page=12&q=" + encodeURIComponent(term)
      );
      renderResults(data.items || []);
    } catch (error) {
      resultsList.innerHTML = "";
      const item = document.createElement("li");
      item.className = "search-result";
      item.textContent = error.message;
      resultsList.appendChild(item);
    }
  }, 200);

  const refreshPreview = window.GlucoTrack.debounce(async function () {
    if (!selectedFood) return;
    const quantity = parseFloat(quantityInput.value);
    if (!isFinite(quantity) || quantity <= 0) {
      previewBox.hidden = true;
      return;
    }
    try {
      const data = await window.GlucoTrack.apiGet(
        "/api/v1/foods/" +
          selectedFood.id +
          "/preview?quantity=" +
          encodeURIComponent(quantity) +
          "&unit=" +
          encodeURIComponent(unitInput.value)
      );
      previewGrid.innerHTML = "";
      Object.keys(LABELS).forEach(function (key) {
        const cell = document.createElement("div");
        cell.className = "preview-box__item";
        cell.setAttribute("data-testid", "preview-" + key);
        const label = document.createElement("span");
        label.textContent = LABELS[key];
        cell.appendChild(label);
        cell.appendChild(
          document.createTextNode(
            window.GlucoTrack.formatNumber(data.nutrition[key]) + " " + UNITS[key]
          )
        );
        previewGrid.appendChild(cell);
      });
      previewBox.hidden = false;
    } catch (error) {
      previewBox.hidden = true;
    }
  }, 180);

  document.querySelectorAll("[data-add-food]").forEach(function (button) {
    button.addEventListener("click", function () {
      open(button.getAttribute("data-add-food"), button.getAttribute("data-meal-label"));
    });
  });

  searchInput.addEventListener("input", runSearch);
  quantityInput.addEventListener("input", refreshPreview);
  unitInput.addEventListener("change", refreshPreview);

  searchInput.addEventListener("keydown", function (event) {
    if (event.key === "Enter") {
      event.preventDefault();
      const first = resultsList.querySelector("button.search-result");
      if (first) first.click();
    }
  });

  form.addEventListener("submit", function (event) {
    if (!foodIdInput.value) {
      event.preventDefault();
      searchInput.focus();
    }
  });
})();
