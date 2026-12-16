from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline

OTHER = "другое"


def build_model(cfg):
    f = cfg["features"]
    vec = TfidfVectorizer(analyzer=f["analyzer"], ngram_range=(f["ngram_min"], f["ngram_max"]),
                          max_features=f["max_features"], lowercase=True)
    clf = LogisticRegression(C=cfg["model"]["C"], max_iter=1000, random_state=cfg["seed"])
    return Pipeline([("tfidf", vec), ("clf", clf)])


def predict(model, text, min_proba):
    # если модель не уверена то отдаем "другое"
    proba = model.predict_proba([text])[0]
    i = proba.argmax()
    label = model.classes_[i]
    if proba[i] < min_proba:
        label = OTHER
    return label, float(proba[i])
