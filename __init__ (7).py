"""
Integration Checklist — spec v10.7 Section 6.5 + Appendix A.

Auto-populated from rule_id + transaction date:
  - Election name, who files, deadline, form, revocability, late relief
  - Post-close action items split by RULE FAMILY (not generic)

CI-6: Rule-specific items, improved §336(e) deadline handling.
"""
from datetime import date, timedelta
from dateutil.relativedelta import relativedelta


# Appendix A election data
ELECTION_DATA = {
    "R-338G-1": {
        "election": "§338(g)",
        "who_files": "Purchasing corporation (unilateral)",
        "deadline_rule": "15th day of 9th month after month of acquisition date",
        "form": "Form 8023",
        "revocable": "No",
        "late_relief": "Reg. §301.9100-3 (PLR required)",
        "additional_forms": ["Form 8883 (Asset Allocation Statement)"],
    },
    "R-338H10-1": {
        "election": "§338(h)(10)",
        "who_files": "Purchasing corp + seller (joint)",
        "deadline_rule": "15th day of 9th month after month of acquisition date",
        "form": "Form 8023",
        "revocable": "No",
        "late_relief": "Reg. §301.9100-3 (PLR required)",
        "additional_forms": [
            "Form 8883 (Asset Allocation Statement)",
            "Form 8594 (buyer and seller, attached to returns)",
        ],
    },
    "R-336E-1": {
        "election": "§336(e)",
        "who_files": "Seller + target (written agreement)",
        "deadline_rule": "Due date (with extensions) of seller's return for the disposition year",
        "form": "Written statement per Reg. §1.336-2(h)(5)",
        "revocable": "No",
        "late_relief": "Reg. §301.9100-3 (PLR required)",
        "additional_forms": [
            "Form 8883 (Asset Allocation Statement)",
            "Form 8594 (buyer and seller, attached to returns)",
        ],
    },
    "R-1060-1": {
        "election": "N/A (direct asset sale — no election required)",
        "who_files": "Both buyer and seller",
        "deadline_rule": "Due date of return for year of sale",
        "form": "Form 8594 (Asset Acquisition Statement)",
        "revocable": "N/A",
        "late_relief": "N/A",
        "additional_forms": [],
    },
    "R-DE-1": {
        "election": "N/A (disregarded entity — treated as asset sale by operation of law)",
        "who_files": "Both buyer and seller",
        "deadline_rule": "Due date of return for year of sale",
        "form": "Form 8594 (if trade or business)",
        "revocable": "N/A",
        "late_relief": "N/A",
        "additional_forms": [],
    },
    "R-STOCK-NOELECT": {
        "election": "None (plain stock sale — no election, no step-up)",
        "who_files": "N/A",
        "deadline_rule": "N/A",
        "form": "N/A",
        "revocable": "N/A",
        "late_relief": "N/A",
        "additional_forms": [],
    },
}

# Rule family classification
ELECTION_RULES = {"R-338G-1", "R-338H10-1"}
WRITTEN_STATEMENT_RULES = {"R-336E-1"}
ASSET_SALE_RULES = {"R-1060-1", "R-DE-1"}
NO_ELECTION_RULES = {"R-STOCK-NOELECT"}


def build_checklist(engine_result, tax_input) -> str:
    """Generate integration checklist (Markdown)."""
    ti = tax_input
    er = engine_result
    r = er.routing
    rule_id = r.rule_id.value if r else "N/A"
    txn_date = ti.transaction_date

    lines = []
    lines.append("# Post-Close Integration Checklist")
    lines.append("")
    lines.append(f"**Transaction Date:** {txn_date or 'Not provided'}")
    lines.append(f"**Selected Structure:** {rule_id}")
    lines.append(f"**Generated:** {date.today().isoformat()}")
    lines.append("")

    # --- Election Details ---
    election_info = ELECTION_DATA.get(rule_id, {})
    if election_info:
        lines.append("## Election Requirements")
        lines.append("")
        lines.append("| Item | Detail |")
        lines.append("|---|---|")
        lines.append(f"| Election | {election_info.get('election', 'N/A')} |")
        lines.append(f"| Who Files | {election_info.get('who_files', 'N/A')} |")
        lines.append(f"| Deadline Rule | {election_info.get('deadline_rule', 'N/A')} |")

        if txn_date:
            computed_deadline = _compute_deadline(rule_id, txn_date)
            if computed_deadline:
                lines.append(f"| **Computed Deadline** | **{computed_deadline}** |")

        lines.append(f"| Form | {election_info.get('form', 'N/A')} |")
        lines.append(f"| Revocable | {election_info.get('revocable', 'N/A')} |")
        lines.append(f"| Late Relief | {election_info.get('late_relief', 'N/A')} |")
        lines.append("")

        if election_info.get("additional_forms"):
            lines.append("### Additional Required Filings")
            lines.append("")
            for form in election_info["additional_forms"]:
                lines.append(f"- [ ] {form}")
            lines.append("")

    # --- Post-Close Action Items (RULE-FAMILY SPECIFIC) ---
    lines.append("## Post-Close Action Items")
    lines.append("")

    if rule_id in ELECTION_RULES:
        _election_checklist(lines, rule_id, ti)
    elif rule_id in WRITTEN_STATEMENT_RULES:
        _written_statement_checklist(lines, rule_id, ti)
    elif rule_id in ASSET_SALE_RULES:
        _asset_sale_checklist(lines, rule_id, ti)
    elif rule_id in NO_ELECTION_RULES:
        _no_election_checklist(lines, rule_id, ti)
    else:
        _generic_checklist(lines, rule_id, ti)

    # --- Common ongoing items ---
    lines.append("### Ongoing")
    lines.append("")
    if rule_id not in NO_ELECTION_RULES:
        lines.append("- [ ] Monitor contingent consideration payments — reallocate per §1060 when paid")
        lines.append("- [ ] Track §197 anti-loss rule (§197(f)(1)) for future intangible dispositions")
    if rule_id in NO_ELECTION_RULES:
        lines.append("- [ ] Monitor §382 NOL limitation (if applicable)")
        lines.append("- [ ] Track target's existing depreciation schedules (no new step-up basis)")
    else:
        lines.append("- [ ] Review state/local tax conformity annually (not all states conform to federal elections)")
    lines.append("")

    # --- Warnings ---
    if er.warnings:
        lines.append("## Flags from Analysis")
        lines.append("")
        for w in er.warnings:
            lines.append(f"- ⚠️ {w}")
        lines.append("")

    # --- Critical deadline warning (election rules only) ---
    if rule_id in ELECTION_RULES:
        lines.append("---")
        lines.append("")
        lines.append("⚠️ **CRITICAL:** Missing the §338 election deadline renders the election INVALID. "
                    "There is NO automatic extension. Rev. Proc. 2013-30 does NOT apply. "
                    "Late relief requires a PLR under Reg. §301.9100-3.")
    elif rule_id in WRITTEN_STATEMENT_RULES:
        lines.append("---")
        lines.append("")
        lines.append("⚠️ **CRITICAL:** The §336(e) written statement must be executed by the seller's "
                    "return due date (with extensions). Failure to timely execute the statement "
                    "means the election is not made. Late relief requires a PLR under Reg. §301.9100-3.")

    return "\n".join(lines)


def _election_checklist(lines, rule_id, ti):
    """§338(g) / §338(h)(10) — election-filing tasks."""
    lines.append("### Immediate (within 30 days)")
    lines.append("")
    lines.append("- [ ] Assign election filing responsibility to specific person/firm")
    lines.append("- [ ] Calendar the §338 election deadline (Form 8023)")
    lines.append("- [ ] Obtain final asset appraisals / FMV determinations")
    lines.append("- [ ] Confirm liability amounts as of measurement date")
    if rule_id == "R-338H10-1":
        lines.append("- [ ] Confirm ALL S corp shareholders have consented to the §338(h)(10) election")
        lines.append("- [ ] Obtain seller's pre-acquisition E&P and tax attribute information")
    lines.append("")

    lines.append("### Before Election Deadline")
    lines.append("")
    lines.append("- [ ] Complete Form 8023 (§338 Election)")
    if rule_id == "R-338H10-1":
        lines.append("- [ ] Obtain joint signatures — both purchasing corporation AND seller")
    else:
        lines.append("- [ ] Purchasing corporation executes Form 8023 (unilateral)")
    lines.append("- [ ] File Form 8023 with applicable return")
    lines.append("")

    lines.append("### Tax Return Filing")
    lines.append("")
    lines.append("- [ ] Prepare Form 8594 (Asset Acquisition Statement) — both buyer and seller")
    lines.append("- [ ] Prepare Form 8883 (Asset Allocation Statement)")
    lines.append("- [ ] Allocate purchase price per §1060 residual method — ensure buyer and seller agree")
    lines.append("- [ ] Compute depreciation/amortization schedules for stepped-up assets")
    lines.append("")


def _written_statement_checklist(lines, rule_id, ti):
    """§336(e) — written statement tasks."""
    lines.append("### Immediate (within 30 days)")
    lines.append("")
    lines.append("- [ ] Assign election filing responsibility to specific person/firm")
    lines.append("- [ ] Calendar the §336(e) statement deadline (seller's return due date)")
    lines.append("- [ ] Obtain final asset appraisals / FMV determinations")
    lines.append("- [ ] Confirm liability amounts as of measurement date")
    lines.append("- [ ] Identify all recently disposed stock (RDS) and nonrecently disposed stock (NRDS) holders")
    lines.append("")

    lines.append("### Before Statement Deadline")
    lines.append("")
    lines.append("- [ ] Draft written §336(e) statement per Reg. §1.336-2(h)(5)")
    lines.append("- [ ] Execute written agreement between seller and target")
    lines.append("- [ ] Compute ADADP and AGUB per Reg. §1.336-3 and §1.336-4")
    lines.append("- [ ] Determine per-holder basis amounts for NRDS holders (GRE analysis)")
    lines.append("")

    lines.append("### Tax Return Filing")
    lines.append("")
    lines.append("- [ ] Prepare Form 8594 (Asset Acquisition Statement) — both buyer and seller")
    lines.append("- [ ] Prepare Form 8883 (Asset Allocation Statement)")
    lines.append("- [ ] Allocate purchase price per §1060 residual method — ensure buyer and seller agree")
    lines.append("- [ ] Compute depreciation/amortization schedules for stepped-up assets")
    lines.append("")


def _asset_sale_checklist(lines, rule_id, ti):
    """R-1060-1 / R-DE-1 — no election required, allocation tasks only."""
    lines.append("### Immediate (within 30 days)")
    lines.append("")
    lines.append("- [ ] Obtain final asset appraisals / FMV determinations")
    lines.append("- [ ] Confirm liability amounts as of closing date")
    lines.append("- [ ] Finalize §1060 residual method allocation between buyer and seller")
    if rule_id == "R-DE-1":
        lines.append("- [ ] Confirm disregarded entity classification (Form 8832 status)")
    lines.append("")

    lines.append("### Tax Return Filing")
    lines.append("")
    lines.append("- [ ] Prepare Form 8594 (Asset Acquisition Statement) — both buyer and seller")
    lines.append("- [ ] Ensure buyer and seller §1060 allocations are CONSISTENT")
    lines.append("- [ ] Compute depreciation/amortization schedules for purchased assets")
    lines.append("- [ ] Review character of seller gain (§1245/§1250 recapture vs §1231 vs capital)")
    lines.append("")


def _no_election_checklist(lines, rule_id, ti):
    """R-STOCK-NOELECT — no election, no step-up."""
    lines.append("### Immediate (within 30 days)")
    lines.append("")
    lines.append("- [ ] Confirm no §338 or §336(e) election is desired (no inside step-up)")
    lines.append("- [ ] Obtain target's existing depreciation/amortization schedules")
    lines.append("- [ ] Identify target's tax attributes (NOLs, credits, E&P)")
    lines.append("- [ ] Evaluate §382 annual limitation on NOL usage")
    lines.append("")

    lines.append("### Tax Return Filing")
    lines.append("")
    lines.append("- [ ] Report stock sale on seller's return (§1001 gain/loss)")
    lines.append("- [ ] Buyer continues target's existing depreciation schedules (no new basis)")
    lines.append("- [ ] Compute §382 limitation: FMV × long-term tax-exempt rate")
    lines.append("- [ ] Track §383 credit limitation (if applicable)")
    lines.append("")


def _generic_checklist(lines, rule_id, ti):
    """Fallback for unrecognized routes."""
    lines.append("### Action Items")
    lines.append("")
    lines.append(f"- [ ] Route {rule_id} requires practitioner review for specific post-close actions")
    lines.append("- [ ] Confirm applicable election requirements with tax advisor")
    lines.append("- [ ] Obtain final asset valuations")
    lines.append("")


def _compute_deadline(rule_id: str, txn_date) -> str:
    """Compute election deadline from transaction date."""
    if isinstance(txn_date, str):
        try:
            txn_date = date.fromisoformat(txn_date)
        except (ValueError, TypeError):
            return None

    if not isinstance(txn_date, date):
        return None

    if rule_id in ("R-338G-1", "R-338H10-1"):
        # 15th day of 9th month after month of acquisition
        deadline = txn_date + relativedelta(months=9)
        deadline = deadline.replace(day=15)
        return deadline.isoformat()

    if rule_id == "R-336E-1":
        # Due date of seller's return for the disposition year.
        # Calendar-year corporate seller: April 15 of year+1 (Form 1120 due 4/15).
        # Calendar-year S corp: March 15 of year+1 (Form 1120-S due 3/15).
        # With extension: +6 months.
        # Build 1 cannot determine seller return type from current inputs,
        # so we provide both dates and flag for review.
        corp_due = date(txn_date.year + 1, 4, 15)
        scorp_due = date(txn_date.year + 1, 3, 15)
        corp_ext = date(txn_date.year + 1, 10, 15)
        scorp_ext = date(txn_date.year + 1, 9, 15)
        return (
            f"C corp seller: {corp_due.isoformat()} (ext: {corp_ext.isoformat()}); "
            f"S corp seller: {scorp_due.isoformat()} (ext: {scorp_ext.isoformat()}). "
            f"⚠️ Confirm seller's return type and fiscal year."
        )

    return None
