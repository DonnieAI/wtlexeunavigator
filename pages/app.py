
#streamlit run app.py
import json
from pathlib import Path
import pandas as pd
import requests
import streamlit as st
from bs4 import BeautifulSoup
from SPARQLWrapper import SPARQLWrapper, JSON
import streamlit.components.v1 as components
import pandas as pd
from pathlib import Path
import importlib
import html as ihtml

st.set_page_config(page_title="Dashboard", layout="wide")
from utils import apply_style_and_logo

apply_style_and_logo()
def styled_scrollable_text(text: str, height_rem: float = 35):
    # Escape so any <tags> from source don't break your layout / inject HTML
    safe = ihtml.escape(text)

    st.markdown(
        f"""
        <div style="
            height: {height_rem}rem;
            overflow-y: auto;
            padding: 1.5rem;
            border: 0.0625rem solid #dcdcdc;
            border-radius: 0.5rem;
            background-color: #005680;
            color: #ffffff;
            font-size: 1.0625rem;
            line-height: 1.8;
            font-family: Georgia, serif;
            white-space: pre-wrap;
        ">
{safe}
        </div>
        """,
        unsafe_allow_html=True,
    )


palette_blue = [
    "#A7D5F2",  # light blue
    "#94CCE8",
    "#81C3DD",
    "#6FBBD3",
    "#5DB2C8",
    "#A9DEF9",  # baby blue
]

palette_green = [
    "#6DC0B8",  # pastel teal
    "#7DCFA8",
    "#8DDC99",
    "#9CE98A",
    "#ABF67B",
    "#C9F9D3",  # mint green
    "#C4E17F",  # lime green
]

palette_other = [
    "#FFD7BA",  # pastel orange
    "#FFE29A",  # pastel yellow
    "#FFB6C1",  # pastel pink
    "#D7BDE2",  # pastel purple
    "#F6C6EA",  # light rose
    "#F7D794",  # peach
    "#E4C1F9",  # lavender
]



ENDPOINT = "https://publications.europa.eu/webapi/rdf/sparql"


# ----------------------------
# Helpers
# ----------------------------
@st.cache_data
def load_eurovoc_json(path: str) -> pd.DataFrame:
    path_obj = Path(path)
    if not path_obj.exists():
        raise FileNotFoundError(f"Cannot find {path_obj.resolve()}")

    with open(path_obj, "r", encoding="utf-8") as f:
        data = json.load(f)

    df = pd.DataFrame(data)
    df["id"] = df["concept"].astype(str).str.split("/").str[-1]
    df = df.dropna(subset=["concept", "label"]).sort_values("label").reset_index(drop=True)
    return df


def build_query_for_concept_uri(concept_uri: str, limit: int = 500) -> str:
    return f"""
                PREFIX cdm:  <http://publications.europa.eu/ontology/cdm#>
                PREFIX purl: <http://purl.org/dc/elements/1.1/>

                SELECT DISTINCT ?celex ?title ?work ?type
                WHERE {{
                ?work cdm:work_is_about_concept_eurovoc <{concept_uri}> ;
                        a ?type .

                FILTER(?type IN (
                    cdm:directive,
                    cdm:regulation,
                    cdm:communication,
                    cdm:delegated_act
                ))

                OPTIONAL {{ ?work cdm:resource_legal_id_celex ?celex }}

                ?expr cdm:expression_belongs_to_work ?work ;
                        cdm:expression_uses_language ?lang ;
                        cdm:expression_title ?title .
                ?lang purl:identifier "ENG" .
                }}
                LIMIT {int(limit)}
                """.strip()


def run_sparql(query: str, endpoint: str = ENDPOINT) -> dict:
    sparql = SPARQLWrapper(endpoint)
    sparql.setQuery(query)
    sparql.setReturnFormat(JSON)
    return sparql.query().convert()


def run_sparql_to_df(query: str) -> pd.DataFrame:
    results = run_sparql(query)
    rows = [{k: b[k]["value"] for k in b.keys()} for b in results["results"]["bindings"]]
    return pd.DataFrame(rows)


def get_html_item_for_work(work_uri: str) -> tuple[str, str] | None:
    """
    Returns (item_url, manif_type) where item_url is the downloadable DOC_1 URL.
    """
    query = f"""
                PREFIX cdm:  <http://publications.europa.eu/ontology/cdm#>
                PREFIX purl: <http://purl.org/dc/elements/1.1/>

                SELECT DISTINCT ?item ?manifType
                WHERE {{
                ?expr  cdm:expression_belongs_to_work <{work_uri}> ;
                        cdm:expression_uses_language ?lang .
                ?lang purl:identifier "ENG" .

                ?manif cdm:manifestation_manifests_expression ?expr ;
                        cdm:manifestation_type ?manifType .

                ?item  cdm:item_belongs_to_manifestation ?manif .

                FILTER( lcase(str(?manifType)) IN ("xhtml","html") )
                }}
                LIMIT 50
                """.strip()

    data = run_sparql(query)
    bindings = data["results"]["bindings"]
    if not bindings:
        return None

    # prefer xhtml
    best = None
    for b in bindings:
        if b["manifType"]["value"].lower() == "xhtml":
            best = b
            break
    if best is None:
        best = bindings[0]

    return best["item"]["value"], best["manifType"]["value"]


@st.cache_data
def download_bytes(url: str) -> tuple[bytes, str]:
    r = requests.get(
        url,
        headers={
            "User-Agent": "Mozilla/5.0",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en",
        },
        timeout=120,
        allow_redirects=True,
    )
    r.raise_for_status()
    content_type = r.headers.get("Content-Type", "")
    return r.content, content_type


def html_to_text(html_bytes: bytes) -> str:
    soup = BeautifulSoup(html_bytes, "lxml")
    return soup.get_text("\n", strip=True)


# ----------------------------
# UI
# ----------------------------
#st.title("EuroVoc → EU Documents → HTML Explorer (CELLAR)")
#------------------------------------------
st.title(f"⚖️  EUROPEAN LEGISLATION DECODER")
st.caption("Source: EU based on EuroVoc")

#--------------------------------------------------------------------------------------------
st.divider()  # <--- Streamlit's built-in separator
#-------------------------------------------------------
with st.expander("How does this tool work? (Click to read)"):
    st.write("""
    This application allows you to explore official EU legal and policy documents.

    - Select a macro subject (energy is now available).
    - Select the target topic related to the macro subject.
    - Define the max number of documents (default = 20)
    - Fetch the document list (onbly in EN)

    The system automatically retrieves the official version of each document.
    """)
#--------------------------------------------------------------------------------------------
st.divider()  # <--- Streamlit's built-in separator
#-------------------------------------------------------


concepts_path = st.text_input("Select macro subject [EuroVoc concept label]", 
                              value="data/eurovoc_results_energy.json")
df_concepts = load_eurovoc_json(concepts_path)

st.caption(f"Loaded {len(df_concepts)} concepts")

default_label = "renewable energy"

labels = df_concepts["label"].tolist()

if default_label in labels:
    default_index = labels.index(default_label)
else:
    default_index = 0  # fallback if not found



selected_row = st.selectbox(
            "Select the target topic related to the macro subject",
            options=df_concepts.to_dict("records"),
            format_func=lambda x: x["label"],
           index=default_index

)
selected_uri = selected_row["concept"]
limit = st.number_input("Max results", min_value=10, max_value=100, value=20, step=5)

# ---- Step 1: fetch list
if "df_docs" not in st.session_state:
    st.session_state.df_docs = None

if st.button("Fetch documents list(ENG)"):
    query = build_query_for_concept_uri(selected_uri, limit=limit)
    #st.code(query, language="sparql")
    df_docs = run_sparql_to_df(query)
    st.session_state.df_docs = df_docs

df_docs = st.session_state.df_docs
if df_docs is not None:
    st.success(f"Returned {len(df_docs)} rows.")
    st.dataframe(
    df_docs,
    use_container_width=True,
    column_config={
        "celex": st.column_config.TextColumn(
            "CELEX",
            help="Official CELEX number",
            width="small"
        ),
        "title": st.column_config.TextColumn(
            "Title",
            width="large"
        ),
        
        "work": st.column_config.TextColumn(
            "work",
            width="large"
        ),
        "type": st.column_config.TextColumn(
            "Document Type",
            width="small"
        )
    },
    hide_index=True)

    st.divider() 

    st.download_button(
        "Download results as CSV",
        data=df_docs.to_csv(index=False).encode("utf-8"),
        file_name="docs_for_concept.csv",
        mime="text/csv",
    )

    # ---- Step 2: explore one work
    st.subheader("Explore a selected document (HTML/XHTML)")

    # Choose a work from the table
    work_options = df_docs["work"].dropna().unique().tolist()
    chosen_work = st.selectbox("Choose work URI", options=work_options)

    if st.button("Explore HTML"):
        item_url_and_type = get_html_item_for_work(chosen_work)
        if not item_url_and_type:
            st.error("No HTML/XHTML item found for this work (ENG).")
        else:
            item_url, manif_type = item_url_and_type
            st.write("Item URL:", item_url)
            #st.write("Manifestation type:", manif_type)

            content, content_type = download_bytes(item_url)
            #s#t.write("HTTP Content-Type:", content_type)

            if "html" not in content_type and "xml" not in content_type:
                st.warning("This DOC_1 is not HTML/XHTML (often it's a PDF). Try another work or add a PDF extractor.")
            else:
                text = html_to_text(content)
                
        #st.write("Item URL:", item_url)

        view_mode = st.radio("View mode", ["iframe (URL)", "inline (downloaded HTML)"], horizontal=True)

        if view_mode == "iframe (URL)":
            components.iframe(item_url, height=800, scrolling=True)
        else:
            html_str = content.decode("utf-8", errors="replace")

            # Extract body only (prevents nested <html>/<body> issues)
            soup = BeautifulSoup(html_str, "lxml")
            body_inner = soup.body.decode_contents() if soup.body else html_str

            boxed_html = f"""
            <style>
            html, body {{
                margin: 0;
                padding: 0;
                background: #eef2f6; /* page background */
            }}

            .page {{
                padding: 18px;
                background: #eef2f6;
            }}

            .card {{
                background: #ffffff;                 /* ✅ white box */
                border: 2px solid #1f4e79;           /* ✅ border */
                border-radius: 10px;
                padding: 24px;                       /* ✅ padding */
                box-shadow: 0 2px 10px rgba(0,0,0,0.08);
                max-width: 1100px;
                margin: 0 auto;
            }}

            /* Make long text wrap nicely */
            .card * {{
                word-break: break-word;
                overflow-wrap: anywhere;
            }}
            </style>

            <div class="page">
            <div class="card">
                {body_inner}
            </div>
            </div>
            """

            components.html(boxed_html, height=900, scrolling=True)