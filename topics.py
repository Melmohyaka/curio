"""Topics, their YouTube search queries, and the keywords a result must mention.

Queries are sent to search.list as-is. Keywords are regular expressions matched
against the *verified* title, description and tags returned by videos.list
(lower-cased, accents removed) to drop off-topic hits.
"""

TOPICS = {
    "itsm": {
        "label": "ITSM",
        "queries": {
            "en": [
                "ITIL incident management explained",
                "ITIL 4 explained",
                "incident vs problem management",
                "IT change management process explained",
                "service desk best practices",
                "ServiceNow explained",
                "SLA vs SLO vs SLI explained",
                "what is ITSM",
                "CMDB explained",
                "major incident management",
            ],
            "fr": [
                "ITIL gestion des incidents",
                "c'est quoi ITIL",
                "ITSM expliqué",
                "gestion des changements ITIL",
                "service desk support informatique",
            ],
        },
        "keywords": [
            r"\bitil", r"\bitsm\b", r"incident", r"service ?desk", r"help ?desk",
            r"servicenow", r"jira service", r"change (management|request|advisory|enablement)",
            r"problem management", r"\bsla", r"\bslo", r"\bcmdb\b", r"service management",
            r"gestion des (incidents|changements|problemes|services|demandes)",
            r"support (informatique|it)\b", r"\bit support", r"\bticket", r"\bit service",
            r"on-?call", r"post-?mortem", r"root cause", r"\bitom\b", r"\bdevops\b",
        ],
    },
    "agritech": {
        "label": "AgriTech",
        "queries": {
            "en": [
                "drip irrigation DIY",
                "vertical farming experiment",
                "hydroponics system explained",
                "precision agriculture technology",
                "agriculture drone spraying",
                "smart farming IoT sensors",
                "aquaponics explained",
                "greenhouse automation",
                "soil moisture sensor irrigation",
                "regenerative agriculture explained",
            ],
            "fr": [
                "irrigation goutte à goutte",
                "ferme verticale",
                "agriculture de précision",
                "hydroponie expliquée",
                "drone agricole",
                "serre automatisée",
            ],
        },
        "keywords": [
            r"irrigat", r"\bfarm", r"agri", r"agtech", r"hydropon", r"aquapon", r"aeropon",
            r"\bcrop", r"\bsoil\b", r"greenhouse", r"\bdrone", r"tractor", r"harvest",
            r"\bferme", r"\bserre", r"goutte", r"\bsol\b", r"recolte", r"maraich", r"potager",
            r"\bplant", r"\bseed", r"semis", r"cultur", r"livestock", r"elevage", r"compost",
            r"fertili", r"\bgarden", r"jardin", r"permacult", r"orchard", r"verger", r"\bwater",
        ],
    },
    "software": {
        "label": "Software",
        "queries": {
            "en": [
                "system design explained",
                "design patterns explained",
                "git tips",
                "docker explained",
                "how DNS works",
                "big O notation explained",
                "clean code tips",
                "code review best practices",
            ],
            "fr": [
                "design pattern expliqué",
                "docker expliqué",
                "git astuces",
                "architecture logicielle expliquée",
            ],
        },
        "keywords": [
            r"\bcod(e|ing|eur)", r"programm", r"develop", r"developpeu", r"software", r"logiciel",
            r"\bgit\b", r"github", r"docker", r"kubernetes", r"\bapi\b", r"database", r"\bsql",
            r"python", r"javascript", r"typescript", r"\bjava\b", r"\brust\b", r"golang",
            r"algorithm", r"algorithme", r"system design", r"architect", r"devops", r"backend",
            r"frontend", r"debug", r"refactor", r"design pattern", r"\bcloud", r"linux",
            r"\bhttp", r"\bdns\b", r"\breact\b", r"big o", r"complexit", r"compil", r"server",
        ],
    },
    "ai": {
        "label": "AI",
        "queries": {
            "en": [
                "machine learning explained",
                "how neural networks work",
                "how large language models work",
                "transformer attention explained",
                "RAG explained",
                "AI agents explained",
                "prompt engineering tips",
            ],
            "fr": [
                "intelligence artificielle expliquée",
                "machine learning expliqué",
                "réseau de neurones expliqué",
                "comment fonctionne ChatGPT",
            ],
        },
        "keywords": [
            r"\bai\b", r"\bia\b", r"artificial intelligence", r"intelligence artificielle",
            r"machine learning", r"apprentissage", r"neural", r"neurone", r"deep learning",
            r"\bllms?\b", r"\bgpt", r"chatgpt", r"claude", r"gemini", r"transformer", r"prompt",
            r"\brag\b", r"embedding", r"\bmodel", r"\bmodele", r"\bagents?\b", r"computer vision",
            r"\bnlp\b", r"diffusion", r"openai", r"anthropic",
        ],
    },
    "entrepreneurship": {
        "label": "Startups",
        "queries": {
            "en": [
                "startup advice for founders",
                "how to validate a business idea",
                "product market fit explained",
                "how to get your first customers",
                "bootstrapping a business",
                "pricing strategy for startups",
            ],
            "fr": [
                "créer son entreprise conseils",
                "entrepreneuriat conseils",
                "trouver ses premiers clients",
                "valider une idée de business",
            ],
        },
        "keywords": [
            r"start-?up", r"founder", r"fondateur", r"entrepreneu", r"business", r"entreprise",
            r"customer", r"\bclients?\b", r"pricing", r"\bprix\b", r"revenue", r"chiffre d.affaires",
            r"product.market fit", r"\bmvp\b", r"bootstrap", r"fundrais", r"levee de fonds",
            r"investor", r"investisseur", r"marketing", r"\bsales\b", r"\bvente", r"\bidea",
            r"\bidee", r"\bsaas\b", r"growth", r"croissance", r"\bprofit",
        ],
    },
    "ecommerce": {
        "label": "E-commerce",
        "queries": {
            "en": [
                "Shopify store tips",
                "ecommerce conversion rate optimization",
                "product photography for ecommerce",
                "Amazon FBA explained",
                "email marketing for ecommerce",
                "ecommerce SEO tips",
            ],
            "fr": [
                "e-commerce conseils",
                "boutique Shopify tuto",
                "taux de conversion e-commerce",
                "vendre en ligne conseils",
            ],
        },
        "keywords": [
            r"e-?commerce", r"\becom", r"shopify", r"woocommerce", r"amazon", r"\bfba\b",
            r"dropship", r"online store", r"boutique", r"vendre en ligne", r"sell(ing)? online",
            r"conversion", r"checkout", r"\bcart\b", r"panier", r"product page", r"fiche produit",
            r"etsy", r"marketplace", r"\bd2c\b", r"\bdtc\b", r"\bseo\b", r"email marketing",
            r"\bstore\b", r"\bproducts?\b", r"\bproduits?\b",
        ],
    },
}

# Order of the topic chips in the UI. ITSM and AgriTech come first (MVP priority).
TOPIC_ORDER = ["itsm", "agritech", "software", "ai", "entrepreneurship", "ecommerce"]
