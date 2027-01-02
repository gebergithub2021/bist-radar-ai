"""FastAPI application."""

import logging
from contextlib import asynccontextmanager

from bist_radar.core.logging import api_logging_context
from fastapi import Depends, FastAPI, HTTPException, Query

from bist_radar.api.news import router as news_router
from bist_radar.api.market_indices import router as market_indices_router
from bist_radar.api.models import (
    ScanItemResponse,
    ScanResponse,
)
from bist_radar.api.scan_service import build_scan_results
from bist_radar.api.serializers import scan_result_to_dict
from bist_radar.data.yahoo_provider import YahooFinanceProvider
from bist_radar.kap.enricher import KapEnricher
from bist_radar.kap.factory import create_kap_provider
from bist_radar.kap.service import KapService
from bist_radar.scanner.engine import ScannerEngine
from bist_radar.api.scan_service import build_scan_results
from bist_radar.api.bist100_scan_service import (
    build_bist100_candidates, build_bist100_candidate_analysis,
)
from bist_radar.fundamentals.provider import FundamentalProvider
from bist_radar.fundamentals.analysis import (
    analyze_fundamentals,
    calculate_pe_ratio,
    calculate_price_to_book,
    calculate_ev_to_sales,
    calculate_ev_to_ebitda,
)
import requests

from bist_radar.fundamentals.kap_financial_client import (
    KapFinancialClient,
)
from bist_radar.fundamentals.kap_http_financial_transport import (
    KapHttpFinancialTransport,
)
from bist_radar.fundamentals.kap_member_resolver import (
    KapMemberResolver,
)
from bist_radar.fundamentals.kap_provider import (
    KapFundamentalProvider,
)
from bist_radar.fundamentals.scoring import (
    calculate_fundamental_score,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    with api_logging_context():
        logger = logging.getLogger(__name__)
        logger.info("BistRadarAI API started.")
        try:
            yield
        finally:
            logger.info("BistRadarAI API stopped.")


app = FastAPI(
    lifespan=lifespan,
    title="BistRadarAI API",
    version="0.1.0",
)
app.include_router(news_router)
app.include_router(market_indices_router)


def get_scanner_engine() -> ScannerEngine:
    """Return scanner engine dependency."""

    provider = YahooFinanceProvider()

    return ScannerEngine(
        provider=provider,
    )

def get_scanner_market_provider() -> YahooFinanceProvider:
    """Return Yahoo Finance market data provider."""

    return YahooFinanceProvider()


def get_kap_enricher() -> KapEnricher | None:
    """Return KAP enricher dependency."""

    kap_provider = create_kap_provider()

    if kap_provider is None:
        return None

    service = KapService(
        provider=kap_provider,
    )

    return KapEnricher(
        service=service,
    )

def build_fundamental_provider(
    session: requests.Session,
) -> FundamentalProvider:
    """Build KAP fundamental data provider."""

    member_resolver = KapMemberResolver.from_kap(
        session=session,
    )

    transport = KapHttpFinancialTransport(
        session=session,
        member_resolver=member_resolver,
    )

    financial_client = KapFinancialClient(
        transport=transport,
    )

    return KapFundamentalProvider(
        financial_client=financial_client,
    )

def get_http_session() -> requests.Session:
    """Return HTTP session dependency."""

    return requests.Session()

def get_fundamental_provider(
    session: requests.Session = Depends(
        get_http_session
    ),
) -> FundamentalProvider:
    """Return KAP fundamental data provider dependency."""

    member_resolver = KapMemberResolver.from_kap(
        session=session,
    )

    transport = KapHttpFinancialTransport(
        session=session,
        member_resolver=member_resolver,
    )

    financial_client = KapFinancialClient(
        transport=transport,
    )

    return KapFundamentalProvider(
        financial_client=financial_client,
    )


@app.get("/health")
def health() -> dict[str, str]:
    """Return API health status."""

    return {
        "status": "ok",
        "service": "BistRadarAI",
    }


@app.get(
    "/scan",
    response_model=ScanResponse,
)
def scan(
    symbols: str = Query(
        default="THYAO,ASELS,TUPRS,KRDMD,EREGL",
    ),
    engine: ScannerEngine = Depends(
        get_scanner_engine
    ),
    kap_enricher: KapEnricher | None = Depends(
        get_kap_enricher
    ),
) -> dict[str, object]:
    """Run radar scan for requested symbols."""

    raw_symbols = [
        symbol.strip().upper()
        for symbol in symbols.split(",")
        if symbol.strip()
    ]

    parsed_symbols = list(
        dict.fromkeys(raw_symbols)
    )

    if not parsed_symbols:
        raise HTTPException(
            status_code=422,
            detail="At least one symbol is required.",
        )

    if len(parsed_symbols) > 20:
        raise HTTPException(
            status_code=422,
            detail="A maximum of 20 symbols is allowed.",
        )

    try:
        scan_results = build_scan_results(
            engine=engine,
            kap_enricher=kap_enricher,
            symbols=parsed_symbols,
        )
    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail=(
                "Market data service is temporarily unavailable."
            ),
        ) from exc

    serialized_results = [
        scan_result_to_dict(result)
        for result in scan_results
    ]

    return {
        "symbols": parsed_symbols,
        "results": serialized_results,
    }


@app.get(
    "/stocks/{symbol}",
    response_model=ScanItemResponse,
)
def stock_detail(
    symbol: str,
    engine: ScannerEngine = Depends(
        get_scanner_engine
    ),
    kap_enricher: KapEnricher | None = Depends(
        get_kap_enricher
    ),
) -> dict[str, object]:
    """Return scan detail for a single stock."""

    parsed_symbol = symbol.strip().upper()

    try:
        scan_results = build_scan_results(
            engine=engine,
            kap_enricher=kap_enricher,
            symbols=[parsed_symbol],
        )
    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail=(
                "Market data service is temporarily unavailable."
            ),
        ) from exc

    if not scan_results:
        raise HTTPException(
            status_code=404,
            detail="Stock data not found.",
        )

    result = scan_results[0]

    return scan_result_to_dict(result)

@app.get("/bist100/candidates")
def bist100_candidates(
        engine: ScannerEngine = Depends(get_scanner_engine),
        kap_enricher: KapEnricher | None = Depends(get_kap_enricher),
    ) -> dict[str, object]:
        """Return BIST 100 candidates with technical score >= 85."""

        results = build_bist100_candidates(
            engine=engine,
            kap_enricher=kap_enricher,
        )

        serialized_results = [
            scan_result_to_dict(result)
            for result in results
        ]

        return {
            "minimum_score": 85,
            "count": len(serialized_results),
            "results": serialized_results,
        }

@app.get("/bist100/analysis")
def bist100_analysis(
    engine: ScannerEngine = Depends(get_scanner_engine),
    kap_enricher: KapEnricher | None = Depends(get_kap_enricher),
    fundamental_provider: FundamentalProvider = Depends(
        get_fundamental_provider
    ),
) -> dict[str, object]:
    """Return technical and fundamental analysis for BIST 100 candidates."""

    results = build_bist100_candidate_analysis(
        engine=engine,
        kap_enricher=kap_enricher,
        fundamental_provider=fundamental_provider,
    )

    serialized_results = []

    for result in results:
        fundamental = result.fundamental

        serialized_results.append(
            {
                "technical": scan_result_to_dict(
                    result.technical
                ),
                "fundamental": (
                    {
                        "symbol": fundamental.symbol,
                        "roe": fundamental.roe,
                        "roe_ttm": fundamental.roe_ttm,
                        "net_margin": fundamental.net_margin,
                        "revenue_growth": (
                            fundamental.revenue_growth
                        ),
                        "net_income_growth": (
                            fundamental.net_income_growth
                        ),
                        "interest_income_growth": (
                            fundamental.interest_income_growth
                        ),
                        "debt_to_equity": (
                            fundamental.debt_to_equity
                        ),
                        "net_debt": fundamental.net_debt,
                        "fundamental_score": (
                            calculate_fundamental_score(
                                fundamental
                            )
                        ),
                    }
                    if fundamental is not None
                    else None
                ),
            }
        )

    return {
        "minimum_score": 85,
        "count": len(serialized_results),
        "results": serialized_results,
    }

@app.get("/fundamentals/{symbol}")
def fundamentals(
    symbol: str,
    provider: FundamentalProvider = Depends(
        get_fundamental_provider
        ),
        market_provider: YahooFinanceProvider = Depends(
            get_scanner_market_provider
        ),
    ) -> dict[str, object]:
    """Return fundamental snapshot and analysis for a stock."""

    parsed_symbol = symbol.strip().upper()

    try:
        snapshot = provider.get_snapshot(
            symbol=parsed_symbol,
        )
    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail=(
                "Fundamental data service is "
                "temporarily unavailable."
            ),
        ) from exc

    analysis = analyze_fundamentals(
        snapshot=snapshot,
    )

    market_cap = market_provider.get_market_cap(
        parsed_symbol
    )

    pe_ratio = calculate_pe_ratio(
        market_cap=market_cap,
        ttm_net_income=snapshot.ttm_net_income,
    )

    price_to_book = calculate_price_to_book(
        market_cap=market_cap,
        total_equity=snapshot.total_equity,
    )

    ev_to_sales = calculate_ev_to_sales(
        market_cap=market_cap,
        net_debt=analysis.net_debt,
        revenue=snapshot.revenue,
    )

    ev_to_ebitda = calculate_ev_to_ebitda(
        market_cap=market_cap,
        net_debt=analysis.net_debt,
        ttm_ebitda=snapshot.ttm_ebitda,
    )

    return {
        "symbol": snapshot.symbol,
        "revenue": snapshot.revenue,
        "net_income": snapshot.net_income,
        "ttm_net_income": snapshot.ttm_net_income,
        "ttm_ebitda": snapshot.ttm_ebitda,
        "total_assets": snapshot.total_assets,
        "total_equity": snapshot.total_equity,
        "total_debt": snapshot.total_debt,
        "cash": snapshot.cash,
        "previous_revenue": snapshot.previous_revenue,
        "previous_net_income": snapshot.previous_net_income,
        "period_end": snapshot.period_end,
        "previous_period_end": snapshot.previous_period_end,
        "valuation": {
            "market_cap": market_cap,
            "pe_ratio": pe_ratio,
            "price_to_book": price_to_book,
            "ev_to_sales": ev_to_sales,
            "ev_to_ebitda": ev_to_ebitda,
        },
        "analysis": {
            "roe": analysis.roe,
            "roe_ttm": analysis.roe_ttm,
            "net_margin": analysis.net_margin,
            "revenue_growth": analysis.revenue_growth,
            "net_income_growth": analysis.net_income_growth,
            "interest_income_growth": (
                analysis.interest_income_growth
            ),
            "debt_to_equity": analysis.debt_to_equity,
            "net_debt": analysis.net_debt,
            "fundamental_score": (
                calculate_fundamental_score(
                    analysis
                )
            ),
        },
    }


@app.get("/strategies/metrics")
def strategy_metrics() -> dict[str, object]:
    """Return technical metrics available for strategy scanning."""

    from bist_radar.strategies.registry import (
        TECHNICAL_METRICS,
    )
    from bist_radar.models.scan_result import ScanResult
    from bist_radar.strategies.metric_adapter import (
        scan_result_to_metrics,
    )

    sample = ScanResult(
        symbol="SAMPLE",
        above_sma20=False,
        rsi_above_50=False,
        macd_bullish=False,
    )

    available_metrics = scan_result_to_metrics(sample)

    technical = sorted(
        metric
        for metric in TECHNICAL_METRICS
        if metric in available_metrics
    )

    return {
        "technical": technical,
        "fundamental": [],
    }

from bist_radar.api.strategy_models import (
    StrategyRequest,
    to_strategy_definition,
)
from bist_radar.strategies.validator import (
    validate_strategy,
)


@app.post("/strategies/validate")
def validate_user_strategy(
    request: StrategyRequest,
) -> dict[str, object]:
    """Validate a user-defined strategy."""

    strategy = to_strategy_definition(request)

    try:
        validate_strategy(strategy)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    return {
        "valid": True,
        "name": strategy.name,
        "universe": strategy.universe,
    }


from bist_radar.strategies.strategy_scan_service import (
    scan_bist100_with_strategy_report,
)

from bist_radar.strategies.validator import (
    validate_scannable_strategy,
)


@app.post("/strategies/scans")
def run_strategy_scan(
    request: StrategyRequest,
    engine: ScannerEngine = Depends(get_scanner_engine),
) -> dict[str, object]:
    """Scan BIST 100 using a user-defined strategy."""

    strategy = to_strategy_definition(request)

    try:
        validate_scannable_strategy(strategy)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    try:
         report = scan_bist100_with_strategy_report(
            strategy=strategy,
            engine=engine,
        )
    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail="Market data service is temporarily unavailable.",
        ) from exc
    matches = report.matches
    unknown = report.unknown
           
    
    def serialize_result(match):
        return {
            "symbol": match.symbol,
            "status": match.evaluation.status.value,
            "conditions": [
                {
                    "metric": condition.condition.metric,
                    "operator": condition.condition.operator.value,
                    "value": condition.condition.value,
                    "compare_to": condition.condition.compare_to,
                    "actual": condition.actual,
                    "expected": condition.expected,
                    "status": condition.status.value,
                }
                for condition in match.evaluation.conditions
            ],
        }

    return {
        "strategy": strategy.name,
        "universe": strategy.universe,
        "count": len(matches),
        "results": [
            serialize_result(match)
            for match in matches
        ],
        "unknown_count": len(unknown),
        "unknown_results": [
            serialize_result(match)
            for match in unknown
        ],
    }



