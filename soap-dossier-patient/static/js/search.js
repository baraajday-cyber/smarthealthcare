document.querySelectorAll("[data-search]").forEach((input) => {
  const rows = document.querySelectorAll(input.dataset.search);
  input.addEventListener("input", () => {
    const query = input.value.toLocaleLowerCase("fr");
    rows.forEach((row) => {
      row.hidden = !row.textContent.toLocaleLowerCase("fr").includes(query);
    });
  });
});
