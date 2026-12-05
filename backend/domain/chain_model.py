"""Infer co-occurring chapters from binary tags and weighted Jaccard neighbors."""
import numpy as np
from sklearn.preprocessing import MultiLabelBinarizer

from core.errors import DomainError
from domain.terms import Chapter, Topic


def infer(topics, rows):
    encoder = MultiLabelBinarizer(classes=[topic.value for topic in Topic])
    history = encoder.fit_transform([row["topics"] for row in rows]).astype(bool)
    requested = encoder.transform([topics])[0].astype(bool)
    overlap = np.logical_and(history, requested).sum(axis=1)
    union = np.logical_or(history, requested).sum(axis=1)
    similarity = overlap / union
    nearest = sorted(range(len(rows)), key=lambda index: (-similarity[index], rows[index]["code"]))[:5]
    chosen = [index for index in nearest if similarity[index] > 0]
    if len(chosen) < 2:
        raise DomainError(409, "Existing precedent chains do not support these notice topics")
    total = sum(float(similarity[index]) for index in chosen)
    scores = {
        chapter.value: sum(float(similarity[index]) for index in chosen if chapter.value in rows[index]["chapters"]) / total
        for chapter in Chapter
    }
    evidence = [{"code": rows[index]["code"], "jaccard": float(similarity[index])} for index in chosen]
    return scores, evidence
