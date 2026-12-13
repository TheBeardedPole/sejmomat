"""MPs' professions in fields. The Sejm's API gives each MP's profession as they stated it ("prawnik",
"nauczyciel akademicki", "dziennikarz, prawnik": 161 wordings among 460 MPs), so for counts they are
put in a dozen fields by the first profession named, by the words in it, in the order below (the first
rule that matches wins: "inżynier rolnik" is farming before engineering). The profession as stated
is always shown beside the field."""
import re
from .i18n import N_

# (field, words that put a profession in it), in order
FIELDS = [
    (N_("Polityka"), r"parlamentarzyst|polityk|poseł|posłank|senator|działacz\w*\s+(?:\w+\s+)?polityczn"),
    (N_("Prawo"), r"prawnik|prawniczk|adwokat|radc\w*\s+prawn|sędzi|prokurator|notariusz|komornik|aplikant|legislator|administratywist|prawo|syndyk|nadzorc\w*\s+sądow"),
    (N_("Zdrowie"), r"lekar|pielęgniar|farmaceut|ratownik\s+medyczn|fizjoterapeut|stomatolog|dentyst|weteryn|położn|diagnost|psychiatr|chirurg|medyk"),
    (N_("Nauka"), r"nauczyciel\w*\s+akademick|profesor|naukow|adiunkt|badacz|pracownik\s+naukow"),
    (N_("Edukacja"), r"nauczyciel|pedagog|wychowaw|katechet|logoped|oligofrenopedagog|dyrektor\s+szkoły"),
    (N_("Rolnictwo"), r"rolni|zootechnik|ogrodni|sadowni|leśni|hodowc|agronom|weterynaryjn"),
    (N_("Gospodarka i biznes"), r"ekonomist|przedsiębior|menedżer|menadżer|manager|doradc\w*\s+podatkow|księgow|bankow|finans|handl|kontroling|"
                            r"rewident|marketing|analityk|kupiec|biznes|właściciel|prezes|przedsiębiorstw|logisty|ubezpiecze|specjalist\w*\s+(?:ds|do\s+spraw)|zarządza|konsultant|sprzedaw"),
    (N_("Administracja i samorząd"), r"urzędni|administracj|administracyjn|administratyw|samorząd|wójt|burmistrz|prezydent|starost|dyplomat|sekretarz|wojewod"),
    (N_("Inżynieria i technika"), r"inżynier|informatyk|programist|technolog|technik|mechanik|elektr|architekt|geodet|budowl|energetyk|automatyk|mechatronik|chemik|fizyk|matematyk"),
    (N_("Nauki społeczne i humanistyczne"), r"politolog|socjolog|historyk|filolog|psycholog|filozof|kulturoznaw|europeist|stosunk|teolog|polonist|"
                                        r"archeolog|geograf|anglist|germanist|rusycyst|bibliotek|filoloż|teatrolo|archiwist|muzealn|pedagog\w*\s+społ|pracownik\s+socjaln|ekolog|biolog"),
    (N_("Media i kultura"), r"dziennikar|aktor|muzyk|artyst|reżyser|wydawc|redaktor|publicyst|piosenkar|plastyk|fotograf|scenograf|pisarz|kompozytor"),
    (N_("Służby mundurowe"), r"żołnierz|oficer|policjant|strażak|funkcjonariusz|wojskow|komandos|pilot|celnik|straż"),
    (N_("Sport"), r"sportow|trener|piłkar|lekkoatlet|olimpij"),
]
_RULES = [(name, re.compile(words, re.I)) for name, words in FIELDS]
OTHER, UNKNOWN = N_("Inne"), N_("Brak danych")
ORDER = [name for name, _ in FIELDS] + [OTHER, UNKNOWN]


def field(profession):
    """The field of a profession as stated (by its first profession), "Inne" or "Brak danych"."""
    p = (profession or "").strip()
    if not p:
        return UNKNOWN
    first = re.split(r"[,;/]|\s+i\s+", p)[0]
    for text in (first, p):     # the first profession named, else any word in the whole
        for name, rule in _RULES:
            if rule.search(text):
                return name
    return OTHER


# education levels as the Sejm's API gives them, highest first (the plan's colours and the tables'
# order); anything else after them
EDUCATION = [N_("wyższe"), N_("średnie policealne/pomaturalne"), N_("średnie zawodowe"), N_("średnie ogólne"), N_("zasadnicze zawodowe"),
             N_("gimnazjalne"), N_("podstawowe")]


def education(level):
    """An MP's education level as an index into EDUCATION (len(EDUCATION) when not given or new)."""
    level = (level or "").strip().lower()
    return EDUCATION.index(level) if level in EDUCATION else len(EDUCATION)


# age groups for the tables (lower bound, label)
AGE_GROUPS = [(0, N_("poniżej 30")), (30, N_("30–39")), (40, N_("40–49")), (50, N_("50–59")), (60, N_("60–69")), (70, N_("70 i więcej"))]


def age(birth, today):
    """Full years from a birth date ("1959-01-04") to `today` (a date), or None."""
    try:
        y, m, d = (int(x) for x in (birth or "")[:10].split("-"))
    except ValueError:
        return None
    return today.year - y - ((today.month, today.day) < (m, d))


def age_group(years):
    """The label of the group an age falls in."""
    return [label for low, label in AGE_GROUPS if years >= low][-1]
