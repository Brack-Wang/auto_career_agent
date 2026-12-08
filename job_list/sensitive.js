'use strict';
const search = document.getElementById('search');
const source = document.getElementById('source');
const category = document.getElementById('category');
const rows = [...document.querySelectorAll('tbody tr')];
function filterRows() {
  const query = search.value.trim().toLowerCase();
  let count = 0;
  for (const row of rows) {
    const show = (source.value === 'all' || row.dataset.source === source.value)
      && (category.value === 'all' || row.dataset.status === category.value)
      && (!query || row.dataset.search.includes(query));
    row.hidden = !show;
    if (show) count++;
  }
  document.getElementById('result-count').textContent = `Showing ${count} / ${rows.length} records - automatic applications on hold`;
  document.getElementById('empty').hidden = count !== 0;
}
search.addEventListener('input', filterRows);
source.addEventListener('change', filterRows);
category.addEventListener('change', filterRows);
filterRows();
