function collectBalances() {
  const balances = {};
  document.querySelectorAll(".balance-input").forEach((el) => {
    if (el.name && el.value !== "") balances[el.name] = el.value;
  });
  return balances;
}

function money(n) {
  if (n == null || isNaN(n)) return "—";
  return "$" + Number(n).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

async function recalculate() {
  const balances = collectBalances();
  const res = await fetch("/api/calculate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_id: window.REPORT_CLIENT.id, balances }),
  });
  if (!res.ok) return;
  const data = await res.json();
  const s = data.sacs;
  const t = data.tcc;
  document.getElementById("excess-val").textContent = money(s.excess);
  document.getElementById("target-val").textContent = money(s.target);
  document.getElementById("c1-ret").textContent = money(t.client1_retirement_total);
  document.getElementById("c2-ret").textContent = money(t.client2_retirement_total);
  document.getElementById("non-ret").textContent = money(t.non_retirement_total);
  document.getElementById("grand-total").textContent = money(t.grand_total);
  document.getElementById("liab-total").textContent = money(t.liabilities_total);
}

document.querySelectorAll(".balance-input").forEach((el) => {
  el.addEventListener("input", () => {
    clearTimeout(window._calcTimer);
    window._calcTimer = setTimeout(recalculate, 300);
  });
});

document.querySelectorAll(".use-last").forEach((btn) => {
  btn.addEventListener("click", () => {
    const target = btn.dataset.target;
    const last = btn.dataset.last;
    const input = document.querySelector(`[name="${target}"]`);
    if (input && last) {
      input.value = last;
      recalculate();
    }
  });
});

document.getElementById("fill-last-btn")?.addEventListener("click", () => {
  document.querySelectorAll(".use-last").forEach((btn) => btn.click());
});

recalculate();
