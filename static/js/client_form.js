const CATEGORIES = [
  { value: "retirement", label: "Retirement" },
  { value: "non_retirement", label: "Non-Retirement" },
  { value: "trust", label: "Trust" },
  { value: "liability", label: "Liability" },
];

const OWNERS = [
  { value: "client1", label: "Client 1" },
  { value: "client2", label: "Client 2" },
  { value: "joint", label: "Joint" },
];

function accountRow(acc = {}) {
  const div = document.createElement("div");
  div.className = "account-row";
  const rate = acc.interest_rate != null ? acc.interest_rate : "";
  div.innerHTML = `
    <label>Owner<select class="acc-owner">
      ${OWNERS.map((o) => `<option value="${o.value}" ${acc.owner === o.value ? "selected" : ""}>${o.label}</option>`).join("")}
    </select></label>
    <label>Category<select class="acc-category">
      ${CATEGORIES.map((c) => `<option value="${c.value}" ${acc.category === c.value ? "selected" : ""}>${c.label}</option>`).join("")}
    </select></label>
    <label>Type<input class="acc-type" value="${acc.account_type || ""}" placeholder="Roth IRA"></label>
    <label>Label<input class="acc-label" value="${acc.label || ""}"></label>
    <label>Last 4<input class="acc-last4" maxlength="4" value="${acc.last_four || ""}"></label>
    <label class="acc-rate-wrap">Interest %<input class="acc-rate" type="number" step="0.01" value="${rate}" placeholder="e.g. 4.5"></label>
    <button type="button" class="btn btn-sm remove-acc">×</button>
  `;
  div.querySelector(".remove-acc").onclick = () => div.remove();
  const catSel = div.querySelector(".acc-category");
  const rateWrap = div.querySelector(".acc-rate-wrap");
  function syncRate() {
    rateWrap.style.display = catSel.value === "liability" ? "" : "none";
  }
  catSel.addEventListener("change", syncRate);
  syncRate();
  return div;
}

function initAccounts() {
  const container = document.getElementById("accounts-container");
  const accounts = window.INITIAL_ACCOUNTS || [];
  if (accounts.length === 0) {
    container.appendChild(accountRow({ owner: "client1", category: "retirement", account_type: "Roth IRA" }));
  } else {
    accounts.forEach((a) => container.appendChild(accountRow(a)));
  }
}

document.getElementById("add-account-btn").onclick = () => {
  document.getElementById("accounts-container").appendChild(accountRow({}));
};

document.getElementById("client-form").onsubmit = async (e) => {
  e.preventDefault();
  const form = e.target;
  const accounts = [...document.querySelectorAll("#accounts-container .account-row")].map((row) => {
    const cat = row.querySelector(".acc-category").value;
    const rateRaw = row.querySelector(".acc-rate").value;
    const rate = cat === "liability" && rateRaw !== "" ? parseFloat(rateRaw) : null;
    return {
      owner: row.querySelector(".acc-owner").value,
      category: cat,
      account_type: row.querySelector(".acc-type").value,
      label: row.querySelector(".acc-label").value || row.querySelector(".acc-type").value,
      last_four: row.querySelector(".acc-last4").value,
      interest_rate: rate,
    };
  });

  const payload = {
    id: document.getElementById("client-id").value || null,
    display_name: form.display_name.value,
    client1_name: form.client1_name.value,
    client1_dob: form.client1_dob.value,
    client1_ssn_last4: form.client1_ssn_last4.value,
    client2_name: form.client2_name.value,
    client2_dob: form.client2_dob.value,
    client2_ssn_last4: form.client2_ssn_last4.value,
    monthly_inflow: form.monthly_inflow.value,
    client1_inflow_share: form.client1_inflow_share.value,
    client2_inflow_share: form.client2_inflow_share.value,
    monthly_outflow: form.monthly_outflow.value,
    insurance_deductibles: form.insurance_deductibles.value,
    private_reserve_target: form.private_reserve_target.value || null,
    trust_address: form.trust_address.value,
    accounts,
  };

  const res = await fetch("/clients/save", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (data.ok) {
    window.location.href = `/clients/${data.client_id}`;
  } else {
    alert(data.error || "Save failed");
  }
};

initAccounts();
