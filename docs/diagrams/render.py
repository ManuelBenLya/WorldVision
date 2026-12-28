"""The diagrams in docs/diagrams, drawn as SVG in the style of AWS architecture diagrams.

Run with `make diagrams`: it downloads the icons (the `diagrams` package's copy of AWS's
architecture icons and of the tools' logos) and renders PNGs with rsvg-convert.
Every box is checked against the code: change the drawing when the architecture changes.
"""

# ruff: noqa: E501  (the drawing is long literal text and coordinates)

from __future__ import annotations

import argparse
import base64
import subprocess
import sys
import tempfile
import zipfile
from html import escape
from pathlib import Path

ICONS_WHEEL = "diagrams==0.25.1"
ICONS = Path()
IMAGES = Path(__file__).resolve().parents[1] / "images"
FONT = "Noto Sans, DejaVu Sans, sans-serif"
INK, MUTED, LINE = "#232F3E", "#545B64", "#687078"
DEFS = """<defs>
<marker id="head" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#687078"/></marker>
<marker id="tail" viewBox="0 0 10 10" refX="1" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M10,0 L0,5 L10,10 z" fill="#687078"/></marker>
</defs>"""
parts: list[str] = []


def img(path):
    return (
        "data:image/png;base64," + base64.b64encode((ICONS / f"{path}.png").read_bytes()).decode()
    )


def screenshot(name):
    return "data:image/png;base64," + base64.b64encode((IMAGES / name).read_bytes()).decode()


def icon(path, cx, cy, size=56):
    parts.append(
        f'<image x="{cx - size / 2}" y="{cy - size / 2}" width="{size}" height="{size}" href="{img(path)}"/>'
    )


def text(x, y, lines, anchor="middle", size=12.5, bold_first=True, color=INK):
    for i, line in enumerate(lines):
        weight = 700 if (i == 0 and bold_first) else 400
        fill = color if i == 0 else MUTED
        fs = size if i == 0 else size - 1
        parts.append(
            f'<text x="{x}" y="{y + i * 16}" text-anchor="{anchor}" font-family="{FONT}" font-size="{fs}" font-weight="{weight}" fill="{fill}">{escape(line)}</text>'
        )


def node(path, cx, cy, lines, size=56, side="below"):
    icon(path, cx, cy, size)
    if side == "below":
        text(cx, cy + size / 2 + 18, lines)
    else:
        text(cx + size / 2 + 12, cy - 4, lines, anchor="start")


def group(x, y, w, h, title, color, fill, glyph=None, dashed=False, title_color=None):
    dash = ' stroke-dasharray="6 4"' if dashed else ""
    parts.append(
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="{color}" stroke-width="1.6"{dash}/>'
    )
    tx = x + 10
    if glyph:
        parts.append(f'<image x="{x}" y="{y}" width="26" height="26" href="{img(glyph)}"/>')
        tx = x + 34
    parts.append(
        f'<text x="{tx}" y="{y + 18}" font-family="{FONT}" font-size="13" font-weight="700" fill="{title_color or color}">{escape(title)}</text>'
    )


def pill(x, y, w, h, label, sub, color):
    parts.append(
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="5" fill="#FFFFFF" stroke="{color}" stroke-width="1.2"/>'
    )
    parts.append(
        f'<text x="{x + 9}" y="{y + h / 2 + 4.5}" font-family="{FONT}" font-size="12" fill="{INK}"><tspan font-weight="700">{escape(label)}</tspan><tspan dx="5" fill="{MUTED}">·</tspan><tspan dx="5" fill="{MUTED}">{escape(sub)}</tspan></text>'
    )


def arrow(points, label=None, at=None, both=False, anchor="middle"):
    d = "M" + " L".join(f"{x},{y}" for x, y in points)
    start = ' marker-start="url(#tail)"' if both else ""
    parts.append(
        f'<path d="{d}" fill="none" stroke="{LINE}" stroke-width="1.6" stroke-dasharray="5 4"{start} marker-end="url(#head)"/>'
    )
    if label:
        x, y = at
        parts.append(
            f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-family="{FONT}" font-size="11.5" font-style="italic" fill="{MUTED}" stroke="#FFFFFF" stroke-width="4" paint-order="stroke">{escape(label)}</text>'
        )


def dot(x, y):
    parts.append(f'<circle cx="{x}" cy="{y}" r="3.5" fill="{LINE}"/>')


def folder(cx, cy, size, color):
    w, h = size, size * 0.78
    x, y = cx - w / 2, cy - h / 2
    parts.append(
        f'<path d="M{x},{y + 6} q0,-6 6,-6 h{w * 0.32} l{w * 0.1},{h * 0.14} h{w * 0.58 - 12} q6,0 6,6 v{h * 0.86 - 6} q0,6 -6,6 h{-w + 12} q-6,0 -6,-6 z" fill="#FFFFFF" stroke="{color}" stroke-width="3"/>'
    )
    parts.append(f'<path d="M{x},{y + h * 0.3} h{w}" stroke="{color}" stroke-width="3"/>')


def folder_node(cx, cy, lines, color, size=52):
    folder(cx, cy, size, color)
    text(cx, cy + size / 2 + 16, lines)


def pill2(x, y, w, h, name, sub, color):
    parts.append(
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="#FFFFFF" stroke="{color}" stroke-width="1.2"/>'
    )
    text(x + 12, y + 20, [name, sub], anchor="start", size=12.5)


def group2(x, y, w, h, title, color, fill, glyph=None, glyph_bg="#FFFFFF"):
    parts.append(
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="{color}" stroke-width="1.6"/>'
    )
    tx = x + 10
    if glyph:
        parts.append(
            f'<rect x="{x}" y="{y}" width="26" height="26" fill="{glyph_bg}" stroke="{color}" stroke-width="1"/>'
        )
        parts.append(f'<image x="{x + 3}" y="{y + 3}" width="20" height="20" href="{img(glyph)}"/>')
        tx = x + 34
    parts.append(
        f'<text x="{tx}" y="{y + 18}" font-family="{FONT}" font-size="13" font-weight="700" fill="{color}">{escape(title)}</text>'
    )


MONO = "DejaVu Sans Mono, monospace"
ORANGE, TEAL, BLUE, GREY, PURPLE, PINK = (
    "#ED7100",
    "#01A88D",
    "#3B48CC",
    "#545B64",
    "#8C4FFF",
    "#E7157B",
)
TINT = {ORANGE: "#FFF5EB", TEAL: "#EEF8F6", BLUE: "#EFF0FB", GREY: "#F2F3F5", PURPLE: "#F5F0FF"}


def card(i, color, glyph, title, sub, body, example_label, example=None, image=None, mono=True):
    x, y, w, h = 210 + i * 262, 170, 242, 470
    parts.append(
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="#FFFFFF" stroke="{color}" stroke-width="1.6"/>'
    )
    parts.append(
        f'<path d="M{x},{y + 8} q0,-8 8,-8 h{w - 16} q8,0 8,8 v50 h{-w} z" fill="{TINT[color]}"/>'
    )
    parts.append(f'<path d="M{x},{y + 58} h{w}" stroke="{color}" stroke-width="1"/>')
    parts.append(f'<circle cx="{x + 22}" cy="{y + 29}" r="13" fill="{color}"/>')
    parts.append(
        f'<text x="{x + 22}" y="{y + 34}" text-anchor="middle" font-family="{FONT}" font-size="14" font-weight="800" fill="#FFFFFF">{i + 1}</text>'
    )
    icon(glyph, x + w - 26, y + 29, 34)
    text(x + 44, y + 25, [title, sub], anchor="start", size=14)
    for k, line in enumerate(body):
        parts.append(
            f'<text x="{x + 14}" y="{y + 84 + k * 17}" font-family="{FONT}" font-size="12.3" fill="{INK}">{escape(line)}</text>'
        )
    bx, by, bw, bh = x + 10, y + 262, w - 20, 198
    parts.append(
        f'<rect x="{bx}" y="{by}" width="{bw}" height="{bh}" rx="5" fill="#F6F7F8" stroke="#D5DBE1"/>'
    )
    parts.append(
        f'<text x="{bx + 9}" y="{by + 16}" font-family="{FONT}" font-size="10.5" font-weight="700" letter-spacing="0.6" fill="{MUTED}">{escape(example_label.upper())}</text>'
    )
    if image:
        # The globe of the chat's screenshot, cropped to the numbered stories around Europe.
        scale = (bw - 2) / 333
        parts.append(
            f'<clipPath id="globe"><rect x="{bx + 1}" y="{by + 24}" width="{bw - 2}" height="{bh - 25}"/></clipPath>'
        )
        parts.append(
            f'<image x="{bx + 1 - 340 * scale}" y="{by + 24 - 420 * scale}" width="{1440 * scale}" '
            f'height="{900 * scale}" clip-path="url(#globe)" href="{screenshot("ask.png")}"/>'
        )
    for k, line in enumerate(example or []):
        font, size = (MONO, 10.8) if mono else (FONT, 11.5)
        parts.append(
            f'<text x="{bx + 9}" y="{by + 36 + k * 14.6}" font-family="{font}" font-size="{size}" fill="{INK}" xml:space="preserve">{escape(line)}</text>'
        )
    return x, y, w, h


def draw_aws() -> None:
    # Title.
    parts.append(
        f'<text x="40" y="58" font-family="{FONT}" font-size="30" font-weight="800" fill="{INK}">WorldVision <tspan fill="#ED7100">on AWS</tspan></text>'
    )
    text(
        40,
        88,
        [
            "Open news data every 15 minutes, a lakehouse on S3 and Athena, LLMs on Bedrock, and a static web app with a news chat.",
            "Serverless in eu-west-1 · about $0.80 a day · every AWS service below is declared in Terraform.",
        ],
        anchor="start",
        size=13.5,
        bold_first=False,
        color=MUTED,
    )

    CX = 1240  # CloudFront, the visitors and the chat's function share a column.

    # Visitors, outside AWS.
    icon("aws/general/users", CX, 128, 50)
    text(CX + 37, 125, ["Visitors", "a browser reads Parquet files"], anchor="start")

    # AWS Cloud and its global services.
    parts.append(
        f'<rect x="300" y="195" width="1430" height="965" fill="none" stroke="{INK}" stroke-width="1.6"/>'
    )
    parts.append(f'<rect x="300" y="195" width="28" height="28" fill="{INK}"/>')
    parts.append(
        '<path d="M306.5,215.5 h15 a4,4 0 0 0 0,-8 a5.5,5.5 0 0 0 -10,-1.5 a3.8,3.8 0 0 0 -5,4.8 a2.4,2.4 0 0 0 0,4.7 z" fill="none" stroke="#FFFFFF" stroke-width="1.5"/>'
    )
    parts.append(
        f'<text x="338" y="214" font-family="{FONT}" font-size="13" font-weight="700" fill="{INK}">AWS Cloud</text>'
    )
    node(
        "aws/cost/budgets",
        470,
        272,
        ["AWS Budgets", "$35 a month · $20 Bedrock", "emails at 50, 80 and 100%"],
        size=52,
        side="right",
    )
    icon("aws/network/cloudfront", CX, 272, 56)
    text(CX - 40, 252, ["Amazon CloudFront", "origin access control · CSP"], anchor="end")

    # Region.
    parts.append(
        '<rect x="320" y="380" width="1390" height="760" fill="none" stroke="#00A4A6" stroke-width="1.6" stroke-dasharray="7 5"/>'
    )
    parts.append(
        '<rect x="320" y="380" width="26" height="26" fill="#00A4A6"/><path d="M328,400 v-13 M328,387 h9 l-2.5,3 l2.5,3 h-9" fill="none" stroke="#FFFFFF" stroke-width="1.5"/>'
    )
    parts.append(
        f'<text x="354" y="398" font-family="{FONT}" font-size="13" font-weight="700" fill="#007A7C">Region · eu-west-1 (Ireland)</text>'
    )

    ORANGE, GREEN, PINK, TEAL = "#ED7100", "#7AA116", "#E7157B", "#01A88D"

    # Column 1: schedules, the pipeline's functions and their image.
    group(345, 420, 280, 140, "Schedules", PINK, "#FDF0F6", "aws/integration/eventbridge")
    node(
        "aws/integration/eventbridge-scheduler",
        485,
        465,
        ["EventBridge Scheduler", "15 min · hourly · 03:25 · monthly", "chat examples on Mondays"],
        size=46,
    )
    group(345, 590, 280, 410, "Pipeline · AWS Lambda", ORANGE, "#FFF5EB", "aws/compute/lambda")
    node("aws/compute/lambda-function", 485, 645, ["ingest", "GDELT events + GKG"], size=50)
    node(
        "aws/compute/lambda-function",
        485,
        775,
        ["slow_sources", "World Bank · UCDP · GeoNames"],
        size=50,
    )
    node(
        "aws/compute/lambda-function",
        485,
        905,
        ["transform", "dbt · LLM labels · groups · export"],
        size=50,
    )
    group(345, 1035, 280, 85, "Container image", ORANGE, "#FFF5EB")
    node(
        "aws/compute/ec2-container-registry",
        395,
        1085,
        ["Amazon ECR", "one image, four functions"],
        size=40,
        side="right",
    )
    arrow([(600, 560), (600, 590)], "invokes", (592, 580), anchor="end")
    arrow([(485, 1035), (485, 1002)], "image", (492, 1024), anchor="start")

    # Column 2: the lakehouse.
    group(
        665,
        420,
        400,
        580,
        "Lakehouse · S3 + Iceberg + Athena",
        GREEN,
        "#F4F8EC",
        "aws/storage/simple-storage-service-s3",
    )
    node(
        "aws/storage/simple-storage-service-s3-bucket", 745, 500, ["Amazon S3", "the lake"], size=56
    )
    for i, (name, sub) in enumerate(
        [
            ("bronze", "Parquet, all text"),
            ("warehouse", "Apache Iceberg tables"),
            ("serving", "runs + manifest"),
            ("ask", "the chat's stories"),
        ]
    ):
        pill(820, 448 + i * 32, 228, 26, name, sub, GREEN)
    node("aws/analytics/athena", 745, 905, ["Amazon Athena", "dbt-athena · Iceberg"], size=56)
    node(
        "aws/analytics/glue-data-catalog",
        965,
        905,
        ["Glue Data Catalog", "a database per layer"],
        size=50,
    )
    arrow([(745, 875), (745, 578)], both=True)
    text(
        757,
        705,
        ["reads bronze", "writes Iceberg", "UNLOADs serving"],
        anchor="start",
        size=11.5,
        bold_first=False,
        color=MUTED,
    )
    arrow([(775, 905), (938, 905)], "tables", (856, 897), both=True)

    # Pipeline into the lake.
    arrow([(512, 775), (645, 775), (645, 500), (715, 500)], "bronze", (690, 492))
    parts.append(
        f'<path d="M512,645 L645,645" fill="none" stroke="{LINE}" stroke-width="1.6" stroke-dasharray="5 4"/>'
    )
    dot(645, 645)
    arrow([(512, 905), (715, 905)], "dbt run", (614, 897))

    # Column 3: the news chat and Bedrock.
    group(1105, 420, 300, 210, "News chat", ORANGE, "#FFF5EB", "aws/compute/lambda")
    node("aws/compute/lambda-function", CX, 557, ["ask", "POST /api/ask"], size=50)
    node("aws/database/dynamodb", 1355, 557, ["DynamoDB", "limits"], size=44)
    arrow([(CX + 27, 557), (1331, 557)], both=True)
    arrow([(1050, 557), (CX - 28, 557)], "stories", (1160, 549))
    group(1105, 680, 300, 320, "Amazon Bedrock", TEAL, "#EEF8F6", "aws/ml/bedrock")
    for i, (name, sub) in enumerate(
        [
            ("gpt-oss-120b", "a headline's news type and place"),
            ("gpt-oss-120b", "the chat's router"),
            ("Titan Text Embeddings v2", "story groups · the chat's search"),
            ("Kimi K3.1", "the chat's answers"),
        ]
    ):
        y = 715 + i * 70
        parts.append(
            f'<rect x="1122" y="{y}" width="266" height="56" rx="6" fill="#FFFFFF" stroke="{TEAL}" stroke-width="1.2"/>'
        )
        parts.append(
            f'<image x="1132" y="{y + 12}" width="32" height="32" href="{img("aws/ml/bedrock")}"/>'
        )
        text(1174, y + 24, [name, sub], anchor="start", size=12.5)
    arrow([(CX, 624), (CX, 678)], both=True)
    text(
        CX + 10,
        656,
        ["route · search · answer"],
        anchor="start",
        size=11.5,
        bold_first=False,
        color=MUTED,
    )
    arrow(
        [(512, 922), (640, 922), (640, 1060), (CX, 1060), (CX, 1002)],
        "label headlines · group stories (hourly)",
        (940, 1052),
    )

    # Column 4: the web build and the alerts.
    group(1445, 420, 245, 210, "Web app", GREEN, "#F4F8EC", "aws/storage/simple-storage-service-s3")
    node(
        "aws/storage/simple-storage-service-s3-bucket",
        1567,
        505,
        ["Amazon S3", "React · MapLibre · Plot"],
        size=52,
    )
    group(1445, 680, 245, 320, "Monitoring", PINK, "#FDF0F6", "aws/management/cloudwatch")
    node(
        "aws/management/cloudwatch-alarm",
        1567,
        750,
        ["Amazon CloudWatch", "logs · error and stall alarms"],
        size=50,
    )
    node(
        "aws/integration/simple-notification-service-sns-email-notification",
        1567,
        900,
        ["Amazon SNS", "email alerts"],
        size=50,
    )
    arrow([(1567, 818), (1567, 870)])

    # CloudFront's three origins, and visitors.
    arrow([(CX, 160), (CX, 240)], "HTTPS", (CX - 10, 214), anchor="end")
    arrow([(CX - 28, 285), (1085, 285), (1085, 525), (1050, 525)], "/serving/*", (1150, 303))
    arrow([(CX + 28, 285), (1567, 285), (1567, 474)], "/*  the web app", (1420, 303))
    arrow([(CX, 302), (CX, 528)], "/api/*", (CX + 8, 470), both=True, anchor="start")

    # Outside AWS: the open data and the laptop.
    group(30, 590, 245, 240, "Open data", "#7D8998", "#F6F7F8")
    node(
        "aws/general/internet-alt1",
        80,
        645,
        ["GDELT 2.0", "every 15 minutes"],
        size=46,
        side="right",
    )
    node(
        "aws/general/internet-alt1",
        80,
        775,
        ["World Bank · UCDP", "GeoNames · monthly"],
        size=46,
        side="right",
    )
    arrow([(275, 645), (458, 645)], "news", (400, 637))
    arrow([(275, 775), (458, 775)], "indicators", (400, 767))
    group(30, 980, 245, 155, "Developer laptop", "#7D8998", "#F6F7F8")
    icon("onprem/iac/terraform", 75, 1035, 46)
    icon("onprem/container/docker", 75, 1095, 46)
    text(108, 1032, ["terraform apply", "everything above"], anchor="start", size=12)
    text(108, 1092, ["make aws-image", "make web-deploy"], anchor="start", size=12)
    arrow([(275, 1085), (372, 1085)])


def draw_local() -> None:
    AIRFLOW, DOCKER, PG, PY, REACT, GREEN, GREY = (
        "#017CEE",
        "#1D63ED",
        "#336791",
        "#3776AB",
        "#0891B2",
        "#5B8C0A",
        "#7D8998",
    )

    # Title.
    parts.append(
        f'<text x="40" y="58" font-family="{FONT}" font-size="30" font-weight="800" fill="{INK}">WorldVision <tspan fill="{AIRFLOW}">locally</tspan></text>'
    )
    text(
        40,
        88,
        [
            "The same ingestion and dbt project as in AWS, on one machine: Airflow in Docker every 15 minutes, DuckDB as the warehouse, the web app on Vite.",
            "Bedrock is the only AWS service the local pipeline calls, for the LLM steps, which are run by hand.",
        ],
        anchor="start",
        size=13.5,
        bold_first=False,
        color=MUTED,
    )

    # The machine.
    parts.append(
        f'<rect x="300" y="170" width="1430" height="910" fill="none" stroke="{INK}" stroke-width="1.6"/>'
    )
    parts.append(f'<rect x="300" y="170" width="28" height="28" fill="{INK}"/>')
    parts.append(
        '<rect x="306" y="177" width="16" height="11" rx="1.5" fill="none" stroke="#FFFFFF" stroke-width="1.5"/><path d="M303.5,191.5 h21" stroke="#FFFFFF" stroke-width="1.8"/>'
    )
    parts.append(
        f'<text x="338" y="189" font-family="{FONT}" font-size="13" font-weight="700" fill="{INK}">Developer machine</text>'
    )

    # Docker Compose: Airflow and its Postgres.
    parts.append(
        f'<rect x="320" y="215" width="690" height="490" fill="none" stroke="{DOCKER}" stroke-width="1.6" stroke-dasharray="7 5"/>'
    )
    parts.append(
        f'<rect x="320" y="215" width="26" height="26" fill="#FFFFFF" stroke="{DOCKER}"/><image x="322" y="217" width="22" height="22" href="{img("onprem/container/docker")}"/>'
    )
    parts.append(
        f'<text x="354" y="233" font-family="{FONT}" font-size="13" font-weight="700" fill="{DOCKER}">Docker Compose · make up</text>'
    )

    group2(
        345,
        255,
        640,
        280,
        "Airflow 3.4 · LocalExecutor",
        AIRFLOW,
        "#EEF6FE",
        "onprem/workflow/airflow",
    )
    node("onprem/workflow/airflow", 440, 325, ["api-server", "UI on 127.0.0.1:8080"], size=48)
    node("onprem/workflow/airflow", 640, 325, ["dag-processor", "parses the DAGs"], size=48)
    node("onprem/workflow/airflow", 870, 325, ["scheduler", "runs the tasks"], size=48)
    pill2(
        365,
        418,
        600,
        50,
        "gdelt_events · every 15 min · one run at a time",
        "ingest_events ∥ ingest_gkg → dbt_build → export_serving",
        AIRFLOW,
    )
    pill2(
        365,
        476,
        600,
        50,
        "slow_sources · monthly",
        "fetch_worldbank · fetch_ucdp · fetch_geonames (bronze only)",
        AIRFLOW,
    )

    group2(345, 585, 640, 100, "PostgreSQL 17", PG, "#EEF3F8", "onprem/database/postgresql")
    node(
        "onprem/database/postgresql",
        395,
        645,
        ["Airflow's metadata", "on 127.0.0.1:5433"],
        size=44,
        side="right",
    )
    arrow([(700, 537), (700, 583)], both=True)
    text(710, 565, ["metadata"], anchor="start", size=11.5, bold_first=False, color=MUTED)

    # On disk: the lake, dbt, the warehouse and the serving runs.
    group2(1050, 215, 660, 490, "On disk · mounted into the containers", GREEN, "#F4F8EC")
    folder_node(1150, 330, ["lake/bronze/", "a Parquet file per slot"], GREEN)
    for i, label in enumerate(
        [
            "gdelt_events · gdelt_gkg",
            "worldbank · ucdp · geonames",
            "headline_labels · story_groups",
        ]
    ):
        pill(
            1062,
            420 + i * 34,
            196,
            26,
            label.split(" · ")[0],
            " · ".join(label.split(" · ")[1:]),
            GREEN,
        )
    node("onprem/analytics/dbt", 1320, 330, ["dbt build", "dbt-duckdb"], size=50)
    folder_node(1320, 565, ["seeds/", "countries · CAMEO", "Natural Earth points"], GREEN, size=44)
    arrow([(1320, 538), (1320, 400)])
    node("onprem/database/duckdb", 1480, 330, ["worldvision.duckdb", "the warehouse"], size=52)
    for i, (name, sub) in enumerate(
        [("staging", "views"), ("intermediate", "views"), ("marts", "tables"), ("srv_*", "views")]
    ):
        pill(1405, 420 + i * 34, 150, 26, name, sub, GREEN)
    folder_node(1630, 330, ["serving/", "runs + _manifest.json"], GREEN)
    arrow([(1180, 330), (1292, 330)], "Parquet", (1236, 322))
    arrow([(1348, 330), (1450, 330)], "builds", (1399, 322))
    arrow([(1510, 330), (1600, 330)], "export", (1555, 322))

    # Airflow's tasks on those files.
    arrow([(896, 330), (1120, 330)], "ingest", (945, 322))
    arrow(
        [(870, 299), (870, 198), (1320, 198), (1320, 303)],
        "dbt_build · export_serving",
        (1095, 190),
    )

    # By hand: the CLI and make.
    group2(
        320,
        745,
        690,
        310,
        ".venv · worldvision CLI and make",
        PY,
        "#EEF3F9",
        "programming/language/python",
    )
    for i, (name, sub) in enumerate(
        [
            ("worldvision headlines classify", "a headline's news type and place"),
            ("worldvision stories group", "stories about the same event"),
            ("make sources", "World Bank · UCDP · GeoNames"),
            ("make backfill · make latest", "GDELT by hand, MD5-checked"),
        ]
    ):
        pill2(340, 785 + i * 64, 320, 54, name, sub, PY)
    for i, (name, sub) in enumerate(
        [
            ("make up · make down", "start and stop Docker Compose"),
            ("make dbt-build", "dbt build + serving export"),
            ("make seeds-refresh", "regenerate the reference seeds"),
            ("make web-dev", "the web app on :5173"),
        ]
    ):
        pill2(672, 785 + i * 64, 318, 54, name, sub, PY)
    arrow([(840, 745), (840, 707)], "make up", (850, 731), anchor="start")

    # Checks.
    group2(1050, 745, 430, 310, "Checks", GREY, "#F6F7F8", "aws/general/toolkit")
    for i, (name, sub) in enumerate(
        [
            ("make ci", "ruff · pytest · dbt build · Vitest · Playwright"),
            ("make parity", "every model on DuckDB and on Athena, row by row"),
            ("make validate", "the index backtested against UCDP"),
            ("GitHub Actions", "the same checks on each push and pull request"),
        ]
    ):
        pill2(1068, 785 + i * 64, 394, 54, name, sub, GREY)

    # The web app.
    group2(1520, 745, 190, 310, "Web app", REACT, "#ECF8FB", "programming/framework/react")
    node("programming/framework/react", 1630, 815, ["React + Vite", "/serving from data/"], size=48)
    node("aws/general/client", 1630, 962, ["Browser", "reads the Parquet files"], size=48)
    arrow([(1630, 888), (1630, 934)], both=True)
    arrow([(1630, 398), (1630, 789)], "/serving", (1622, 730), anchor="end")

    # Outside: the open data and Bedrock.
    group2(30, 385, 245, 250, "Open data", GREY, "#F6F7F8")
    node(
        "aws/general/internet-alt1",
        72,
        443,
        ["GDELT 2.0", "events + GKG, 15 min"],
        size=40,
        side="right",
    )
    node(
        "aws/general/internet-alt1",
        72,
        501,
        ["World Bank · UCDP", "GeoNames · monthly"],
        size=40,
        side="right",
    )
    node(
        "aws/general/internet-alt1",
        72,
        580,
        ["Natural Earth", "seeds · by hand"],
        size=40,
        side="right",
    )
    arrow([(275, 443), (363, 443)])
    arrow([(275, 501), (363, 501)])
    group2(30, 760, 245, 150, "AWS · eu-west-1", INK, "#F6F7F8")
    node(
        "aws/ml/bedrock",
        75,
        844,
        ["Amazon Bedrock", "gpt-oss-120b · Titan v2", "AWS_PROFILE"],
        size=46,
        side="right",
    )
    arrow([(338, 844), (277, 844)], both=True)


def draw_chat() -> None:
    # Title.
    parts.append(
        f'<text x="40" y="58" font-family="{FONT}" font-size="30" font-weight="800" fill="{INK}">Ask the news <tspan fill="{TEAL}">· how the chat answers</tspan></text>'
    )
    text(
        40,
        88,
        [
            "Retrieval-augmented generation over the week's headlines: one LLM turns the question into a search, the code finds the stories,",
            "another LLM answers only from them, and the code checks every citation. About 15 seconds and a few cents a question (ADR-0014).",
        ],
        anchor="start",
        size=13.5,
        bold_first=False,
        color=MUTED,
    )

    # The visitor and the question.
    icon("aws/general/users", 105, 205, 50)
    text(105, 250, ["A visitor", "in any language"])
    parts.append(
        f'<rect x="28" y="282" width="160" height="92" rx="10" fill="#FFFFFF" stroke="{INK}" stroke-width="1.4"/>'
    )
    parts.append(
        f'<path d="M95,282 l10,-12 l10,12" fill="#FFFFFF" stroke="{INK}" stroke-width="1.4"/><path d="M96.5,283.2 h17" stroke="#FFFFFF" stroke-width="2.5"/>'
    )
    for k, line in enumerate(["¿Qué ha pasado", "en España estos", "días?"]):
        parts.append(
            f'<text x="42" y="{307 + k * 19}" font-family="{FONT}" font-size="15" font-style="italic" fill="{INK}">{escape(line)}</text>'
        )
    text(108, 396, ["POST /api/ask", "via CloudFront"], size=11.5, bold_first=False, color=MUTED)
    arrow([(188, 328), (208, 328)])

    card(
        0,
        BLUE,
        "aws/database/dynamodb",
        "Limits",
        "DynamoDB, first",
        [
            "3 questions per visitor a day.",
            "$0.15 reserved on the day's $1",
            "and the month's $5, in one write.",
            "One of 2 answers at a time;",
            "3 turns per conversation.",
            "Refused: the panel says why,",
            "and nothing is spent.",
        ],
        "the reservation",
        [
            "budget#2026-12-18  +0.15",
            "budget#2026-12     +0.15",
            "",
            "after the answer, both are",
            "settled to the real cost:",
            "a few cents. A question that",
            "fails is given back.",
        ],
    )
    card(
        1,
        TEAL,
        "aws/ml/bedrock",
        "Router",
        "gpt-oss-120b",
        [
            "Turns the question and the",
            "conversation into a search;",
            "it does not answer.",
            "kind: news, out_of_window or",
            "off_topic. A follow-up points",
            'back with refs ("that attack").',
            "Unknown places and types are",
            "dropped, days clamped to 0-6.",
        ],
        "e.g. · the format in its prompt",
        [
            '{"language": "Spanish",',
            ' "kind": "news",',
            ' "countries": ["ESP"],',
            ' "continents": [],',
            ' "news_types": [],',
            ' "days_from": 6,',
            ' "days_to": 0,',
            ' "search": null,',
            ' "refs": []}',
        ],
    )
    card(
        2,
        ORANGE,
        "aws/compute/lambda",
        "Retrieval",
        "the code, in memory",
        [
            "Filters the week's stories by",
            "place (read from the headline),",
            "news type and days.",
            "Search words: Titan makes a",
            "vector; score = cosine + 0.15 \u00d7",
            "words matched + 0.05 \u00d7 importance.",
            "No search words: importance.",
            "Same event (cosine ≥ 0.60):",
            "folded into one story.",
        ],
        "up to 20 stories · ~2,000 tokens",
        [
            "• Catalan separatist",
            "  Puigdemont returns to Spain",
            "  after 9 years in self-",
            "  imposed exile",
            "  Barcelona · 28 headlines",
            "• EU prosecutor's office",
            "  searches Spain's far-right",
            "  Vox party headquarters…",
            "  Madrid · 20 headlines",
            "• …",
        ],
    )
    card(
        3,
        TEAL,
        "aws/ml/bedrock",
        "Answer",
        "Kimi K3.1",
        [
            "Answers in JSON from the",
            "stories it is given, and nothing",
            "it knows. Its rules:",
            "· only what the headlines say",
            "· one story per point, cited",
            "· claims stay claims",
            "· the question's language",
            "· 6 points of 35 words at most",
            "· a note for what they can't tell",
        ],
        "the real answer, 18 Dec",
        [
            '{"intro": "Esto es lo que',
            "  cuentan los titulares de",
            '  estos días sobre España:",',
            ' "points": [',
            '  {"text": "El exlíder',
            "   independentista catalán",
            "   Carles Puigdemont regresó",
            '   a España tras nueve años…",',
            '   "story": 1},',
            "  … 5 more points],",
            ' "note": ""}',
        ],
    )
    card(
        4,
        GREY,
        "aws/general/toolkit",
        "Check",
        "the code, not a model",
        [
            "Valid JSON? Does every point",
            "cite one of the stories given?",
            "6 points, 35 words at most?",
            "Points, or a note that says",
            "why there are none?",
            "A fault goes back to Kimi once.",
            "A second one fails the question,",
            "which is given back to the",
            "visitor.",
        ],
        "a fault, sent back",
        [
            '"a point is longer than',
            " 35 words. Answer again,",
            ' JSON only."',
            "",
            "every point cites a story",
            "between 1 and 20       ✓",
            "points ≤ 6             ✓",
        ],
    )
    card(
        5,
        PURPLE,
        "aws/general/client",
        "On the map",
        "the browser",
        [
            "Each point with its number.",
            "The cited stories are numbered",
            "on the globe, whatever the",
            "filters; a number flies the",
            "globe to its story.",
            "The conversation is kept",
            "server-side, so a follow-up",
            '("and the second one?") works.',
        ],
        "the cited stories",
        image=True,
    )
    for i in range(5):
        x = 210 + i * 262 + 242
        arrow([(x, 199), (x + 18, 199)])

    # Every hour: the index the chat searches.
    group(
        210,
        680,
        790,
        270,
        "Every hour · what the chat searches (the transform function)",
        ORANGE,
        "#FFFAF4",
        "aws/compute/lambda",
    )
    node("aws/compute/lambda-function", 275, 785, ["transform", "every hour"], size=46)
    node(
        "aws/ml/bedrock",
        435,
        785,
        ["Titan v2 · gpt-oss-120b", "a vector, type and place", "per headline"],
        size=46,
    )
    node(
        "aws/storage/simple-storage-service-s3-bucket",
        605,
        785,
        ["bronze/", "story_groups", "headline_labels"],
        size=46,
    )
    node(
        "aws/analytics/athena",
        765,
        785,
        ["srv_ask_stories", "dbt on Athena: the", "window's 7 days"],
        size=46,
    )
    node(
        "aws/storage/simple-storage-service-s3-bucket",
        925,
        785,
        ["ask/", "private, with", "each run"],
        size=46,
    )
    for a, b in [(275, 435), (435, 605), (605, 765), (765, 925)]:
        arrow([(a + 28, 785), (b - 28, 785)])
    arrow(
        [(925, 760), (925, 660), (855, 660), (855, 642)],
        "loaded into the ask function's memory",
        (930, 674),
        anchor="start",
    )

    # Why Kimi K3.1.
    group(
        1020,
        680,
        742,
        270,
        "Why Kimi K3.1 · five models, 40 frozen questions, before going live",
        TEAL,
        "#FFFFFF",
        "aws/ml/bedrock",
    )
    rows = [
        ("Kimi K3.1", 100.0, "0.066", "pass"),
        ("Amazon Nova Pro", 92.8, "0.004", "fail"),
        ("gpt-oss-120b", 90.8, "0.001", "fail"),
        ("Qwen3-VL 235B", 80.1, "0.003", "fail"),
        ("MiniMax M2.5", 78.8, "0.003", "fail"),
    ]
    x0, x1, top = 1160, 1500, 742
    parts.append(
        f'<text x="{x0}" y="{top - 14}" font-family="{FONT}" font-size="11.5" fill="{MUTED}">sentences supported by the headlines they cite</text>'
    )
    parts.append(
        f'<text x="1640" y="{top - 14}" text-anchor="end" font-family="{FONT}" font-size="11.5" fill="{MUTED}">$ / answer</text>'
    )
    xr = x0 + (x1 - x0) * 0.95
    parts.append(
        f'<path d="M{xr},{top - 4} V{top + 5 * 28 - 2}" stroke="{INK}" stroke-width="1.2" stroke-dasharray="3 3"/>'
    )
    parts.append(
        f'<text x="{xr}" y="{top + 5 * 28 + 12}" text-anchor="middle" font-family="{FONT}" font-size="11" fill="{INK}">needed: 95%</text>'
    )
    for k, (name, pct, usd, result) in enumerate(rows):
        y = top + k * 28
        wbar = (x1 - x0) * pct / 100
        fill = TEAL if result == "pass" else "#AEB6C1"
        parts.append(
            f'<text x="{x0 - 10}" y="{y + 13}" text-anchor="end" font-family="{FONT}" font-size="12.3" font-weight="{700 if result == "pass" else 400}" fill="{INK}">{name}</text>'
        )
        parts.append(
            f'<path d="M{x0},{y + 2} h{wbar - 4} q4,0 4,4 v10 q0,4 -4,4 h{-(wbar - 4)} z" fill="{fill}"/>'
        )
        parts.append(
            f'<text x="{x0 + wbar - 7}" y="{y + 13.5}" text-anchor="end" font-family="{FONT}" font-size="12" font-weight="700" fill="{"#FFFFFF" if result == "pass" else INK}">{pct:g}%</text>'
        )
        parts.append(
            f'<text x="1640" y="{y + 13}" text-anchor="end" font-family="{FONT}" font-size="12" fill="{INK}">{usd}</text>'
        )
        parts.append(
            f'<text x="1662" y="{y + 13}" font-family="{FONT}" font-size="12" font-weight="700" fill="{TEAL if result == "pass" else MUTED}">{result}</text>'
        )
    text(
        1040,
        top + 5 * 28 + 34,
        [
            "Also needed: no unsupported sentence, 4 of 5 declines and 38 of 40 answers in the question's language.",
            "Sentences labelled blind by Claude, a single labeller. The cheapest model that passed was chosen.",
        ],
        anchor="start",
        size=11.5,
        bold_first=False,
        color=MUTED,
    )


DIAGRAMS = {
    "aws": (draw_aws, 1760, 1190),
    "local": (draw_local, 1760, 1110),
    "chat": (draw_chat, 1790, 980),
}


def download_icons(into: Path) -> Path:
    """The PNG icons of the diagrams package's wheel: only images are read from it."""
    subprocess.run(
        [sys.executable, "-m", "pip", "download", "-q", "--no-deps", "-d", str(into), ICONS_WHEEL],
        check=True,
    )
    (wheel,) = into.glob("diagrams-*.whl")
    with zipfile.ZipFile(wheel) as archive:
        for member in archive.namelist():
            if member.startswith("resources/") and member.endswith(".png"):
                archive.extract(member, into)
    return into / "resources"


def main() -> None:
    global ICONS
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--icons", type=Path, help="an extracted resources/ (default: download)")
    parser.add_argument("--out", type=Path, default=Path(__file__).parent)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        ICONS = args.icons or download_icons(Path(tmp))
        for name, (draw, width, height) in DIAGRAMS.items():
            parts.clear()
            draw()
            svg = Path(tmp) / f"{name}.svg"
            svg.write_text(
                f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
                f'viewBox="0 0 {width} {height}">{DEFS}<rect width="{width}" height="{height}" '
                f'fill="#FFFFFF"/>' + "".join(parts) + "</svg>"
            )
            png = args.out / f"{name}.png"
            subprocess.run(
                ["rsvg-convert", "-w", str(width * 2), str(svg), "-o", str(png)], check=True
            )
            print(png)


if __name__ == "__main__":
    main()
