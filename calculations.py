"""SACS and TCC calculation rules per PRD (deterministic, no AI)."""


def fmt_money(value: float) -> str:
    return f"${value:,.2f}"


def compute_sacs(client: dict, balances: dict) -> dict:
    inflow = float(client["monthly_inflow"])
    outflow = float(client["monthly_outflow"])
    excess = inflow - outflow
    deductibles = float(client.get("insurance_deductibles") or 0)
    computed_target = (6 * outflow) + deductibles
    target = (
        float(client["private_reserve_target"])
        if client.get("private_reserve_target")
        else computed_target
    )
    private_reserve_balance = float(balances.get("private_reserve_balance") or 0)
    schwab_balance = float(balances.get("schwab_brokerage_balance") or 0)
    cash_balance = float(balances.get("schwab_cash_balance") or 0)

    return {
        "inflow": inflow,
        "outflow": outflow,
        "excess": excess,
        "target": target,
        "computed_target": computed_target,
        "private_reserve_balance": private_reserve_balance,
        "schwab_brokerage_balance": schwab_balance,
        "schwab_cash_balance": cash_balance,
    }


def compute_tcc(client: dict, accounts: list, balances: dict) -> dict:
    account_values = []
    c1_ret = 0.0
    c2_ret = 0.0
    non_ret = 0.0
    trust_value = float(balances.get("trust_value") or 0)
    liabilities_total = 0.0
    liability_items = []

    for acc in accounts:
        key = f"account_{acc['id']}"
        bal = float(balances.get(key) or 0)
        cash = float(balances.get(f"{key}_cash") or 0)
        entry = {
            **acc,
            "balance": bal,
            "cash_balance": cash,
        }
        account_values.append(entry)

        if acc["category"] == "retirement":
            if acc["owner"] == "client1":
                c1_ret += bal
            elif acc["owner"] == "client2":
                c2_ret += bal
        elif acc["category"] == "non_retirement":
            non_ret += bal
        elif acc["category"] == "liability":
            liabilities_total += bal
            liability_items.append(entry)

    grand_total = c1_ret + c2_ret + non_ret + trust_value

    return {
        "accounts": account_values,
        "client1_retirement_total": c1_ret,
        "client2_retirement_total": c2_ret,
        "non_retirement_total": non_ret,
        "trust_value": trust_value,
        "grand_total": grand_total,
        "liabilities_total": liabilities_total,
        "liability_items": liability_items,
    }


def build_full_calculations(client: dict, accounts: list, balances: dict) -> dict:
    sacs = compute_sacs(client, balances)
    tcc = compute_tcc(client, accounts, balances)
    return {"sacs": sacs, "tcc": tcc}


def validate_balances(accounts: list, balances: dict) -> list[str]:
    errors = []
    required_sacs = ["private_reserve_balance", "schwab_brokerage_balance"]
    for field in required_sacs:
        if balances.get(field) in (None, ""):
            errors.append(f"Missing required field: {field.replace('_', ' ').title()}")

    has_trust = any(a["category"] == "trust" for a in accounts)
    if has_trust and balances.get("trust_value") in (None, ""):
        errors.append("Missing Zillow / Trust home value")

    for acc in accounts:
        if acc["category"] in ("retirement", "non_retirement", "liability"):
            key = f"account_{acc['id']}"
            if balances.get(key) in (None, ""):
                label = acc.get("label") or acc["account_type"]
                errors.append(f"Missing balance for {label}")

    return errors
