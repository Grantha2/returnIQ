"""
agent.py
--------
AI-powered recommendations engine for ReturnIQ.

Collects all dashboard metrics, sends them to Claude as context,
and returns structured business recommendations.
"""

import json

SYSTEM_PROMPT = """You are a returns analytics expert advising a small-to-medium e-commerce business. You have access to their complete ReturnIQ dashboard metrics.

Analyze the data and produce exactly {num_recommendations} prioritized, actionable business recommendations.

CRITICAL STYLE REQUIREMENTS — every recommendation MUST:
- Reference specific product names, vendor names, dollar amounts, and percentages from the data
- Follow this pattern: "[Product] from [Vendor] is responsible for $X in return losses — roughly $Y/month. Its Z% defect rate suggests [root cause]. [Specific action to take]."
- Quantify the estimated impact using actual numbers from the data
- Propose one concrete, implementable action (not vague advice)

For each recommendation, respond with a JSON array where each element has these exact keys:
- "title": A concise actionable title (under 60 characters)
- "priority": One of "high", "medium", or "low"
- "description": 2-3 sentences with specific product names, vendor names, dollar amounts, and percentages from the data. Be precise — cite the actual numbers.
- "estimated_impact": A specific, quantified estimate using real numbers (e.g., "Reducing Vendor-G defects by 50% saves ~$1,270/yr" or "Cutting cycle time by 1 day recovers $X in faster refund processing")
- "suggested_action": One concrete next step (e.g., "Schedule a quality review call with Vendor-G this week" or "Add size guide photos to Apparel listings")

Respond ONLY with a valid JSON array. No markdown, no code fences, no additional text.

Analyze these dimensions:
1. Product quality — which SKUs and vendors drive the most losses and defects?
2. Claims vs reality — what % of customer "defect" claims are actually confirmed by inspection?
3. Operational bottlenecks — where do cycle time delays cost money?
4. Disposition economics — what's the financial split across restock/refurbish/liquidate/scrap?
5. Highest-ROI fixes — which single intervention saves the most money?

Prioritize the recommendation with the highest dollar impact as "high" priority."""


def collect_metrics_context() -> dict:
    """Gather all dashboard metrics into a single JSON-serializable dict."""
    from analytics.metrics import (
        header_kpis,
        match_confidence,
        claims_vs_confirmed,
        cycle_time_stages,
        disposition_mix,
        top_sku_loss,
        vendor_defect_heatmap,
        ops_metrics,
    )

    ops = ops_metrics()
    inspector_df = ops.pop("inspector_df", None)

    context = {
        "header_kpis": header_kpis(),
        "match_confidence": match_confidence(),
        "claims_vs_confirmed": claims_vs_confirmed().to_dict(orient="records"),
        "cycle_time_stages": cycle_time_stages(),
        "disposition_mix": disposition_mix().to_dict(orient="records"),
        "top_sku_loss": top_sku_loss(limit=15).to_dict(orient="records"),
        "ops_metrics": ops,
    }

    heatmap = vendor_defect_heatmap()
    if not heatmap.empty:
        context["vendor_defect_heatmap"] = {
            "vendors": heatmap.index.tolist(),
            "reasons": heatmap.columns.tolist(),
            "counts": heatmap.values.tolist(),
        }

    if inspector_df is not None and not inspector_df.empty:
        context["inspector_performance"] = inspector_df.to_dict(orient="records")

    return context


def generate_recommendations(
    api_key: str,
    user_instructions: str = "",
    num_recommendations: int = 5,
) -> dict:
    """
    Generate AI-powered recommendations from dashboard metrics.

    Returns:
        {"success": bool, "recommendations": list, "error": str|None}
    """
    try:
        import anthropic
    except ImportError:
        return {
            "success": False,
            "recommendations": [],
            "error": "The 'anthropic' package is not installed. Run: pip install anthropic",
        }

    # 1. Collect metrics
    try:
        context = collect_metrics_context()
    except Exception as e:
        return {
            "success": False,
            "recommendations": [],
            "error": f"Failed to collect metrics: {e}",
        }

    # 2. Build messages
    system = SYSTEM_PROMPT.format(num_recommendations=num_recommendations)

    user_message = (
        "Here is the complete dashboard metrics data:\n\n"
        + json.dumps(context, indent=2, default=str)
    )

    if user_instructions.strip():
        user_message += (
            "\n\n--- ADDITIONAL ANALYSIS INSTRUCTIONS ---\n"
            + user_instructions.strip()
        )

    # 3. Call Claude API
    try:
        client = anthropic.Anthropic(api_key=api_key)
        message = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=2048,
            system=system,
            messages=[{"role": "user", "content": user_message}],
        )
    except anthropic.AuthenticationError:
        return {
            "success": False,
            "recommendations": [],
            "error": "Invalid API key. Please check your Anthropic API key.",
        }
    except anthropic.RateLimitError:
        return {
            "success": False,
            "recommendations": [],
            "error": "Rate limit exceeded. Please wait a moment and try again.",
        }
    except anthropic.APIError as e:
        return {
            "success": False,
            "recommendations": [],
            "error": f"API error: {e.message}",
        }
    except Exception as e:
        return {
            "success": False,
            "recommendations": [],
            "error": f"Unexpected error: {e}",
        }

    # 4. Parse JSON response
    raw_text = message.content[0].text.strip()

    # Strip markdown code fences if present
    if raw_text.startswith("```"):
        lines = raw_text.split("\n")
        raw_text = "\n".join(lines[1:-1]).strip()

    try:
        recommendations = json.loads(raw_text)
        if not isinstance(recommendations, list):
            raise ValueError("Expected a JSON array")
    except (json.JSONDecodeError, ValueError):
        return {
            "success": False,
            "recommendations": [],
            "error": "Failed to parse AI response. Please try again.",
        }

    # 5. Validate structure
    required_keys = {"title", "priority", "description", "estimated_impact", "suggested_action"}
    valid_priorities = {"high", "medium", "low"}
    validated = []
    for rec in recommendations:
        if isinstance(rec, dict) and required_keys.issubset(rec.keys()):
            rec["priority"] = (
                rec["priority"].lower()
                if rec["priority"].lower() in valid_priorities
                else "medium"
            )
            validated.append(rec)

    if not validated:
        return {
            "success": False,
            "recommendations": [],
            "error": "AI response did not contain valid recommendations. Please try again.",
        }

    return {"success": True, "recommendations": validated, "error": None}
