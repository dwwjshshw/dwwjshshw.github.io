"""Amazon Kindle 各语言分类节点与发现关键词。"""

LANGS = [
    {
        "code": "zh", "label": "中文", "field": "Chinese",
        "nodes": ["7735167011", "7588761011"],
        "keywords": ["繁體中文版", "简体中文版", "古典名著", "中華傳世珍藏", "四大名著", "论语",
                     "红楼梦", "西游记", "鲁迅", "金庸", "武侠", "玄幻", "穿越", "言情",
                     "科幻", "悬疑", "儿童 绘本", "诗词", "哲学", "心理学", "投资 理财",
                     "编程", "中医", "养生", "佛教", "圣经", "英语 学习", "历史 中国"],
        "pages": 32,
    },
    {
        "code": "ja", "label": "日本語", "field": "Japanese",
        "nodes": ["7735165011"],
        "keywords": ["小説", "漫画", "ビジネス", "自己啓発", "歴史", "料理", "語学", "ミステリー",
                     "ファンタジー", "恋愛"],
        "pages": 24,
    },
    {
        "code": "ko", "label": "한국어", "field": "Korean",
        "nodes": ["158212011"],
        "keywords": ["소설", "만화", "자기계발", "역사", "요리", "판타지", "로맨스"],
        "pages": 16,
    },
    {
        "code": "fr", "label": "Français", "field": "French",
        "nodes": ["7735163011"],
        "keywords": ["roman", "cuisine", "histoire", "philosophie", "développement personnel",
                     "policier", "science-fiction"],
        "pages": 20,
    },
    {
        "code": "de", "label": "Deutsch", "field": "German",
        "nodes": ["7735162011"],
        "keywords": ["Roman", "Kochen", "Geschichte", "Philosophie", "Ratgeber", "Krimi",
                     "Fantasy"],
        "pages": 20,
    },
    {
        "code": "es", "label": "Español", "field": "Spanish",
        "nodes": ["7735161011", "7588769011"],
        "keywords": ["novela", "cocina", "historia", "filosofía", "autoayuda", "misterio",
                     "fantasía"],
        "pages": 20,
    },
    {
        "code": "it", "label": "Italiano", "field": "Italian",
        "nodes": ["7735164011", "7588765011"],
        "keywords": ["romanzo", "cucina", "storia", "filosofia", "self-help", "giallo",
                     "fantasy"],
        "pages": 16,
    },
    {
        "code": "pt", "label": "Português", "field": "Portuguese",
        "nodes": ["7735166011", "7588767011"],
        "keywords": ["romance", "culinária", "história", "filosofia", "autoajuda", "fantasia"],
        "pages": 16,
    },
    {
        "code": "ru", "label": "Русский", "field": "Russian",
        "nodes": ["7735169011"],
        "keywords": ["роман", "кулинария", "история", "философия", "саморазвитие", "фэнтези",
                     "детектив"],
        "pages": 20,
    },
    {
        "code": "nl", "label": "Nederlands", "field": "Dutch",
        "nodes": ["7735171011"],
        "keywords": ["roman", "koken", "geschiedenis", "filosofie", "fantasy"],
        "pages": 12,
    },
    {
        "code": "ar", "label": "العربية", "field": "Arabic",
        "nodes": ["7735197011"],
        "keywords": ["رواية", "طبخ", "تاريخ", "فلسفة", "تنمية بشرية"],
        "pages": 12,
    },
    {
        "code": "hi", "label": "हिन्दी", "field": "Hindi",
        "nodes": ["7763491011"],
        "keywords": ["उपन्यास", "रसोई", "इतिहास", "दर्शन", "कहानी"],
        "pages": 10,
    },
]

BY_CODE = {l["code"]: l for l in LANGS}
