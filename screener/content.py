"""ショート動画のネタ帳（企画案リスト）を作る。

材料:
  - スクリーニング結果（割安株・NISA向け高配当株）
  - 開示イベント（増配・減配・業績修正）… J-Quants の決算短信データから検出
  - 決算発表予定
  - IR メモ（data/ir_notes.toml）
  - YouTube のトレンド（関心度の高いテーマほど優先度アップ）
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from .analysis import Result
from .jquants import Event, to_ticker
from .report import code, rank_nisa, rank_value
from .trends import Trend

TDNET_URL = "https://www.release.tdnet.info/inbs/I_main_00.html"


@dataclass
class Idea:
    title: str            # 動画タイトル案（30字前後）
    hook: str             # 最初の2秒で言う一言
    points: list[str]     # 動画で伝える事実
    keyword: str          # 関連するトレンドキーワード
    priority: float
    check: list[str] = field(default_factory=list)  # 公開前に確認すること


def _by_ticker(results: list[Result]) -> dict[str, Result]:
    return {r.stock.ticker: r for r in results}


def _stock_points(r: Result) -> list[str]:
    s = r.stock
    pts = []
    if s.dividend_yield:
        line = f"配当利回り {s.dividend_yield:.2%}"
        if s.payout_ratio:
            line += f"（配当性向 {s.payout_ratio:.0%}）"
        pts.append(line)
    if r.dividend_cuts is not None:
        pts.append(f"過去{r.dividend_years}年の減配 {r.dividend_cuts}回")
    if s.per and s.pbr:
        pts.append(f"PER {s.per:.1f}倍 / PBR {s.pbr:.2f}倍 / ROE {s.roe:.1%}" if s.roe is not None
                   else f"PER {s.per:.1f}倍 / PBR {s.pbr:.2f}倍")
    if s.ir_policy:
        pts.append(f"会社の方針: {s.ir_policy}")
    if r.warnings:
        pts.append("注意点: " + "・".join(r.warnings))
    return pts


def _event_ideas(events: list[Event], res: dict[str, Result]) -> list[Idea]:
    ideas = []
    for e in sorted(events, key=lambda e: (-e.priority, e.date)):
        if e.kind == "決算発表":
            continue
        r = res.get(e.ticker)
        name = r.stock.name if r else e.name
        pts = [f"{e.date} 発表: {e.detail}"] + (_stock_points(r) if r else [])
        y = f"利回り{r.stock.dividend_yield:.1%}" if r and r.stock.dividend_yield else ""
        if e.kind in ("増配", "増配予想"):
            title = f"{name}が{e.kind}！{y}"
            hook = f"{name}が配当を増やすと発表しました。"
            kw = "増配"
        elif e.kind in ("減配", "減配予想"):
            title = f"【注意】{name}が{e.kind} 持ち続けて大丈夫？"
            hook = f"{name}が配当を減らすと発表しました。"
            kw = "減配"
        elif e.kind == "上方修正":
            title = f"{name}が上方修正 株価はまだ割安？"
            hook = f"{name}が今期の利益見通しを引き上げました。"
            kw = f"{name} 株"
        else:
            title = f"{name}が下方修正 配当は大丈夫？"
            hook = f"{name}が今期の利益見通しを引き下げました。"
            kw = f"{name} 株"
        src = (f"EDINET で有価証券報告書（{r.stock.doc_id}）の原文を確認" if r and r.stock.doc_id
               else f"TDnet で {code(e.ticker)} の開示原文を確認（{TDNET_URL}）")
        ideas.append(Idea(title, hook, pts, kw, e.priority, [src]))
    return ideas


def _ranking_ideas(results: list[Result], cfg: dict) -> list[Idea]:
    ideas = []
    nisa = rank_nisa(results, 3)
    if nisa:
        pts = [f"{i + 1}位 {r.stock.name}({code(r.stock.ticker)}) 利回り{r.stock.dividend_yield:.1%}"
               + (f" 減配{r.dividend_cuts}回" if r.dividend_cuts is not None else "")
               for i, r in enumerate(nisa)]
        ideas.append(Idea("新NISAで持ちたい高配当株TOP3", "利回りだけで選ぶと危ない。減配しにくさも見てランキングにしました。",
                          pts + ["採点: 利回り・配当性向・減配履歴・財務・ROE"], "新NISA 高配当株", 6))
    value = rank_value(results, 3)
    if value:
        pts = [f"{i + 1}位 {r.stock.name}({code(r.stock.ticker)}) 理論株価まで{r.margin_of_safety:+.0%}"
               + (f" PBR{r.stock.pbr:.2f}" if r.stock.pbr else "")
               for i, r in enumerate(value)]
        low_pbr = any(r.stock.pbr and r.stock.pbr < 1 for r in value)
        title = "PBR1倍割れなのに稼ぐ力あり 割安株TOP3" if low_pbr else "理論株価より安い日本株TOP3"
        ideas.append(Idea(title, "会社の価値に比べて、株価が安すぎるかもしれない銘柄です。",
                          pts + ["理論株価 = 残余利益モデルとグレアム数の平均"], "割安株", 5))
    # 高利回りの罠
    danger = cfg["nisa"]["yield_danger"]
    traps = [r for r in results if r.stock.dividend_yield and
             (r.stock.dividend_yield >= danger or (r.stock.dividend_yield >= 0.045 and r.warnings))]
    if traps:
        r = max(traps, key=lambda r: r.stock.dividend_yield)
        ideas.append(Idea(f"利回り{r.stock.dividend_yield:.1%}の{r.stock.name} 飛びついて大丈夫？",
                          "利回りが高すぎる株には理由があることが多いです。",
                          _stock_points(r) + [*r.nisa_notes], "高配当株", 5.5))
    return ideas


def _calendar_ideas(calendar: list[dict], res: dict[str, Result]) -> list[Idea]:
    upcoming = []
    for c in calendar:
        r = res.get(to_ticker(c.get("Code", "")))
        if r and (r.is_nisa_pick or r.is_undervalued):
            upcoming.append((c.get("SchDate") or "", r))
    if not upcoming:
        return []
    upcoming.sort(key=lambda x: x[0])
    pts = [f"{d} {r.stock.name}({code(r.stock.ticker)}) 利回り{r.stock.dividend_yield or 0:.1%}"
           for d, r in upcoming[:5]]
    return [Idea("もうすぐ決算！注目の高配当・割安株", "決算で配当が増えるか、ここに注目です。",
                 pts + ["見るポイント: 配当予想の修正・通期予想の進捗"], "日本株 決算", 4)]


def build_ideas(results: list[Result], events: list[Event], calendar: list[dict],
                trends: list[Trend], cfg: dict) -> list[Idea]:
    res = _by_ticker(results)
    ideas = _event_ideas(events, res) + _ranking_ideas(results, cfg) + _calendar_ideas(calendar, res)

    # トレンドで優先度を補正（一番見られているキーワードに +3）
    if trends:
        top = max(t.total_views for t in trends) or 1
        views = {t.keyword: t.total_views for t in trends}
        for idea in ideas:
            for kw, v in views.items():
                if kw == idea.keyword or idea.keyword in kw or kw in idea.keyword:
                    idea.priority += 3 * v / top
                    break
    return sorted(ideas, key=lambda i: i.priority, reverse=True)


def trend_keywords(results: list[Result], cfg: dict, max_stocks: int = 5) -> list[str]:
    kws = list(cfg.get("trends", {}).get("keywords", []))
    for r in (rank_nisa(results, max_stocks) + rank_value(results, max_stocks))[:max_stocks]:
        kw = f"{r.stock.name} 株"
        if kw not in kws:
            kws.append(kw)
    return kws


def write_plan(path, ideas: list[Idea], events: list[Event], calendar: list[dict],
               trends: list[Trend], results: list[Result], credit_lines: list[str] | None = None) -> None:
    as_of = max((r.stock.as_of for r in results if r.stock.as_of), default="")
    L = [f"# ショート動画ネタ帳（{date.today():%Y-%m-%d} 作成）", "",
         f"**データ時点: {as_of or '不明'}**（動画内で必ず表示する）", ""]

    L += ["## 企画案（優先度順）", ""]
    for i, idea in enumerate(ideas, 1):
        L += [f"### {i}. {idea.title}", f"- 冒頭のひとこと: 「{idea.hook}」"]
        L += [f"- {p}" for p in idea.points]
        L += [f"- 関連キーワード: {idea.keyword} / 優先度 {idea.priority:.1f}"]
        L += [f"- [ ] {c}" for c in idea.check]
        L.append("")

    if trends:
        L += ["## YouTube の関心度（直近7日・上位動画の合計再生数）", "",
              "| キーワード | 合計再生数 | 一番伸びている動画 |", "|---|---:|---|"]
        for t in trends:
            L.append(f"| {t.keyword} | {t.total_views:,} | [{t.top_title[:30]}]({t.top_url}) |" if t.top_url
                     else f"| {t.keyword} | {t.total_views:,} | - |")
        L.append("")

    if events:
        L += ["## 開示イベント", "", "| 日付 | 銘柄 | 種類 | 内容 |", "|---|---|---|---|"]
        names = {r.stock.ticker: r.stock.name for r in results}
        for e in sorted(events, key=lambda e: e.date, reverse=True):
            L.append(f"| {e.date} | {names.get(e.ticker, e.name)}({code(e.ticker)}) | {e.kind} | {e.detail} |")
        L.append("")

    if calendar:
        res = _by_ticker(results)
        mine = [c for c in calendar if to_ticker(c.get("Code", "")) in res]
        L += [f"## 決算発表予定（全{len(calendar)}社中、ウォッチリスト{len(mine)}社）", ""]
        for c in sorted(mine, key=lambda c: c.get("SchDate") or ""):
            L.append(f"- {c.get('SchDate') or '未定'} {c.get('CoName', '')}（{c.get('FQName', '')}）")
        L.append("")

    if credit_lines:
        L += ["## 出典表記（動画の概要欄・画面に載せる）", "", *[f"- {c}" for c in credit_lines], ""]
        docs = [r.stock for r in results if r.stock.doc_id]
        if docs:
            L += ["使った有価証券報告書（EDINET で書類管理番号を検索すると原文を確認できます）:", ""]
            L += [f"- {s.name}: {s.doc_id}（{s.fy_end} 期）" for s in docs]
            L.append("")

    L += ["## 公開前チェックリスト", "",
          "- [ ] 数字を TDnet / 会社IR の原文で確認した",
          "- [ ] 「データ時点」を画面に表示した",
          "- [ ] 出典表記（EDINET をもとに作成した旨・株価の確認先）を概要欄と画面に載せた",
          "- [ ] 「買い」「必ず上がる」等の断定をしていない（紹介・解説の形にした）",
          "- [ ] 「投資助言ではありません。投資は自己責任で」を表示した",
          "- [ ] 自分が保有している銘柄なら、保有していると明示した",
          "- [ ] 他人の動画・記事・図表をそのまま使っていない"]
    path.write_text("\n".join(L) + "\n", encoding="utf-8")
