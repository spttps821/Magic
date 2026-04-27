"""
Section 4.2 — §338(g) Election (R-338G-1).

Spec v10.7 Section 4.2 computation steps:
  Step 1: Compute ADSP (Aggregate Deemed Sale Price)
    - GUR gross-up
    - Tax circularity solver (Branch A: C corp)
  Step 2: Target deemed sale gain/loss per asset
  Step 3: Compute AGUB (Adjusted Grossed-Up Basis)
    - GBRPS gross-up with costs-after-gross-up rule
    - NRPS basis (historic or GRE)
  Step 4: Allocate AGUB among assets (§1060 residual method)
  Step 5: Double tax result (seller stock gain + target deemed sale)

CRITICAL: ADSP ≠ AGUB in §338(g). ADSP includes the deemed-sale tax liability.
AGUB is the buyer's aggregate basis, which does NOT include the tax liability.

Authority: IRC §338(a), (g); Reg. §1.338-4 (ADSP); Reg. §1.338-5 (AGUB)
"""
from dataclasses import dataclass, field
from decimal import Decimal

from app.shared.decimal_utils import ZERO, ONE, HUNDRED, to_decimal, pct_to_decimal
from app.shared.models import TaxInput
from app.engine.allocations.residual_1060 import (
    allocate_residual, AllocationResult, AssetAllocationDetail,
)


@dataclass
class ADSPResult:
    """ADSP computation output."""
    gur: Decimal = ZERO
    gur_net: Decimal = ZERO
    non_tax_liabilities: Decimal = ZERO
    asset_basis: Decimal = ZERO
    tax_rate: Decimal = ZERO
    deemed_sale_tax: Decimal = ZERO
    adsp: Decimal = ZERO
    deemed_sale_gain: Decimal = ZERO
    is_circular: bool = False


@dataclass
class AGUBResult:
    """AGUB computation output."""
    pct_rps: Decimal = ZERO
    pct_nrps: Decimal = ZERO
    buyer_basis_rps: Decimal = ZERO
    acq_costs_rps: Decimal = ZERO
    raw_grossed_up_rps: Decimal = ZERO
    gbrps: Decimal = ZERO
    basis_nrps: Decimal = ZERO
    gre_made: bool = False
    nrps_basis_after_gre: Decimal = ZERO
    liabilities: Decimal = ZERO
    agub: Decimal = ZERO


@dataclass
class Sec338gResult:
    """Complete §338(g) computation output."""
    adsp_result: ADSPResult = field(default_factory=ADSPResult)
    agub_result: AGUBResult = field(default_factory=AGUBResult)
    adsp_allocation: AllocationResult = field(default_factory=AllocationResult)
    agub_allocation: AllocationResult = field(default_factory=AllocationResult)
    target_deemed_sale_gain: Decimal = ZERO
    target_level_tax: Decimal = ZERO
    # Step 5: seller stock gain NOT computed here — requires seller stock basis
    # which is not part of the §338(g) module's input contract.
    # Seller tax cost is computed by the seller_tax module (Section 7).
    warnings: list[str] = field(default_factory=list)
    intermediates: dict = field(default_factory=dict)


# ---------------------------------------------------------------------------
# ADSP Computation (Step 1)
# ---------------------------------------------------------------------------

def compute_adsp(
    gur_net: Decimal,
    non_tax_liabilities: Decimal,
    asset_basis: Decimal,
    tax_rate: Decimal,
) -> ADSPResult:
    """
    Compute ADSP using the algebraic closed-form for C corp targets.

    Spec Section 4.2 Branch A:
    ADSP = (GUR_net + Non_tax_liabilities - Tax_rate × Asset_basis) / (1 - Tax_rate)

    This solves the circularity where deemed-sale tax is a liability of Old Target,
    which increases ADSP, which increases gain, which increases tax.

    Authority: Reg. §1.338-4(b)(2), (g) Example 1
    """
    if tax_rate <= ZERO or tax_rate >= ONE:
        # No tax or invalid rate — no circularity
        adsp = gur_net + non_tax_liabilities
        return ADSPResult(
            gur_net=gur_net,
            non_tax_liabilities=non_tax_liabilities,
            asset_basis=asset_basis,
            tax_rate=tax_rate,
            deemed_sale_tax=ZERO,
            adsp=adsp,
            deemed_sale_gain=adsp - asset_basis,
            is_circular=False,
        )

    # Branch A algebraic formula
    numerator = gur_net + non_tax_liabilities - (tax_rate * asset_basis)
    denominator = ONE - tax_rate
    adsp = numerator / denominator

    deemed_sale_gain = adsp - asset_basis
    deemed_sale_tax = deemed_sale_gain * tax_rate

    return ADSPResult(
        gur_net=gur_net,
        non_tax_liabilities=non_tax_liabilities,
        asset_basis=asset_basis,
        tax_rate=tax_rate,
        deemed_sale_tax=deemed_sale_tax,
        adsp=adsp,
        deemed_sale_gain=deemed_sale_gain,
        is_circular=True,
    )


# ---------------------------------------------------------------------------
# AGUB Computation (Step 3)
# ---------------------------------------------------------------------------

def compute_agub(
    purchase_price: Decimal,
    pct_rps: Decimal,
    pct_nrps: Decimal,
    basis_nrps: Decimal,
    acq_costs: Decimal,
    liabilities: Decimal,
    gre_made: bool = False,
) -> AGUBResult:
    """
    Compute AGUB per spec Section 4.2 Step 3.

    GBRPS = (Buyer_basis_in_RPS × (100% - Pct_NRPS) / Pct_RPS) + Acq_costs
    NOTE: Costs are added AFTER gross-up, not grossed up themselves.
    Reg. §1.338-5(c)(1)-(3)

    For 100% purchases (Pct_NRPS = 0):
    AGUB = Purchase_price + Acq_costs + Liabilities
    """
    # Convert percentages to decimals
    pct_rps_dec = pct_to_decimal(pct_rps) if pct_rps > ONE else pct_rps
    pct_nrps_dec = pct_to_decimal(pct_nrps) if pct_nrps > ONE else pct_nrps

    buyer_basis_rps = purchase_price  # cost basis of recently purchased stock

    if pct_rps_dec <= ZERO:
        # Edge case: no recently purchased stock
        raw_grossed_up = ZERO
    elif pct_nrps_dec <= ZERO:
        # 100% purchase — no gross-up needed
        raw_grossed_up = buyer_basis_rps
    else:
        # Gross-up: basis × (1 - Pct_NRPS) / Pct_RPS
        # Per Reg. §1.338-5(c)(1): gross up WITHOUT costs first
        raw_grossed_up = buyer_basis_rps * (ONE - pct_nrps_dec) / pct_rps_dec

    # Add acquisition costs AFTER gross-up (Reg. §1.338-5(c)(3))
    gbrps = raw_grossed_up + acq_costs

    # NRPS basis
    if gre_made and pct_nrps_dec > ZERO:
        # GRE steps up NRPS basis to FMV equivalent
        # Per Reg. §1.338-5(d)(3): basis amount = raw_grossed_up × Pct_NRPS / (1 - Pct_NRPS)
        nrps_basis_after_gre = raw_grossed_up * pct_nrps_dec / (ONE - pct_nrps_dec)
    else:
        nrps_basis_after_gre = basis_nrps

    agub = gbrps + nrps_basis_after_gre + liabilities

    return AGUBResult(
        pct_rps=pct_rps,
        pct_nrps=pct_nrps,
        buyer_basis_rps=buyer_basis_rps,
        acq_costs_rps=acq_costs,
        raw_grossed_up_rps=raw_grossed_up,
        gbrps=gbrps,
        basis_nrps=basis_nrps,
        gre_made=gre_made,
        nrps_basis_after_gre=nrps_basis_after_gre,
        liabilities=liabilities,
        agub=agub,
    )


# ---------------------------------------------------------------------------
# Full §338(g) Computation
# ---------------------------------------------------------------------------

def compute_338g(tax_input: TaxInput) -> Sec338gResult:
    """
    Run the complete §338(g) computation per spec Section 4.2.

    Steps 1-5: ADSP (with circularity), deemed sale, AGUB, allocation, double tax.
    """
    ti = tax_input
    warnings = []
    intermediates = {}

    # Determine percentages
    pct_rps = ti.percent_recently_purchased_stock or ti.percent_acquired
    pct_nrps = ti.percent_nonrecently_purchased_stock or ZERO
    basis_nrps = ti.basis_nonrecently_purchased_stock or ZERO

    # Step 1a: GUR = Amount_realized_on_RPS / Pct_RPS
    # For §338(g), amount realized on RPS = purchase price
    pct_rps_dec = pct_to_decimal(pct_rps) if pct_rps > ONE else pct_rps
    if pct_rps_dec > ZERO:
        gur = ti.purchase_price / pct_rps_dec
    else:
        gur = ti.purchase_price
        warnings.append("Pct_RPS is zero — cannot compute GUR gross-up")

    # Step 1b: GUR_net = GUR - Selling_costs
    gur_net = gur - ti.transaction_costs_seller

    intermediates["gur"] = str(gur)
    intermediates["gur_net"] = str(gur_net)

    # Step 1c: ADSP with circularity solver
    # For §338(g), C corp target: full circularity (Branch A)
    asset_basis = ti.target_aggregate_tax_basis
    non_tax_liabilities = ti.liabilities_assumed
    tax_rate = ti.federal_corporate_rate

    adsp_result = compute_adsp(
        gur_net=gur_net,
        non_tax_liabilities=non_tax_liabilities,
        asset_basis=asset_basis,
        tax_rate=tax_rate,
    )
    adsp_result.gur = gur

    intermediates["adsp"] = str(adsp_result.adsp)
    intermediates["deemed_sale_gain"] = str(adsp_result.deemed_sale_gain)
    intermediates["deemed_sale_tax"] = str(adsp_result.deemed_sale_tax)
    intermediates["is_circular"] = str(adsp_result.is_circular)

    # Step 2: Target deemed sale — allocate ADSP among assets
    adsp_allocation = allocate_residual(adsp_result.adsp, ti.asset_classes)
    warnings.extend(adsp_allocation.warnings)

    target_deemed_sale_gain = adsp_result.deemed_sale_gain

    # Step 3: AGUB
    agub_result = compute_agub(
        purchase_price=ti.purchase_price,
        pct_rps=pct_rps,
        pct_nrps=pct_nrps,
        basis_nrps=basis_nrps,
        acq_costs=ti.transaction_costs_buyer,
        liabilities=ti.liabilities_assumed,
        gre_made=False,  # §338(g) GRE is optional, default to no
    )

    intermediates["agub"] = str(agub_result.agub)
    intermediates["gbrps"] = str(agub_result.gbrps)

    # Step 4: Allocate AGUB among assets
    agub_allocation = allocate_residual(agub_result.agub, ti.asset_classes)
    warnings.extend(agub_allocation.warnings)

    # Step 5: Double tax — target-level tax only
    # Seller stock gain requires seller's stock basis, which is not part of
    # the §338(g) module's input contract. Seller tax is computed in Section 7.
    target_level_tax = adsp_result.deemed_sale_tax

    warnings.append("WARNING: §338(g) causes DOUBLE TAX on domestic C corp targets. "
                     "Consider §338(h)(10) or §336(e) instead.")
    warnings.append("Seller stock-level tax not computed in this module — see Section 7 seller tax.")

    intermediates["target_level_tax"] = str(target_level_tax)
    intermediates["adsp_ne_agub"] = f"ADSP={adsp_result.adsp}, AGUB={agub_result.agub}"

    return Sec338gResult(
        adsp_result=adsp_result,
        agub_result=agub_result,
        adsp_allocation=adsp_allocation,
        agub_allocation=agub_allocation,
        target_deemed_sale_gain=target_deemed_sale_gain,
        target_level_tax=target_level_tax,
        warnings=warnings,
        intermediates=intermediates,
    )
