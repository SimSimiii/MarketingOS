from app.knowledge.compiler import _readings
from app.knowledge.corpus import Document, SourceCorpus


def test_packing_saves_calls_without_losing_or_splitting_any_source():
    docs = [Document(id=str(i), title=str(i), content=chr(65+i)*size)
            for i, size in enumerate([6,6,4,4])]
    plan = _readings(SourceCorpus.from_documents(docs), 10, 100)
    assert len(plan.batches) == 2
    assert all(sum(len(item.text) for item in batch) <= 10 for batch in plan.batches)
    assert sorted((item.document.id,item.text) for batch in plan.batches for item in batch) == sorted((d.id,d.content) for d in docs)
    assert plan.unread == 0


def test_packing_keeps_the_original_read_budget_and_reports_unread_text():
    docs = [Document(id=str(i), title=str(i), content=chr(65+i)*size)
            for i,size in enumerate([6,6,4,4])]
    plan = _readings(SourceCorpus.from_documents(docs),10,12)
    assert plan.unread == 8
    assert {item.document.id for batch in plan.batches for item in batch} == {"0","1"}


def test_equal_call_count_preserves_original_order():
    docs = [Document(id=str(i),title=str(i),content=chr(65+i)*size)
            for i,size in enumerate([4,6,6])]
    plan = _readings(SourceCorpus.from_documents(docs),10,100)
    assert [[item.document.id for item in batch] for batch in plan.batches] == [["0","1"],["2"]]


def test_one_long_source_cannot_buy_most_of_a_compile_but_a_lone_document_is_read_whole():
    from app.knowledge.compiler import _EVIDENCE_DOCUMENT_CHARS

    changelog = Document(id="log", title="Changelog", content="Release note paragraph.\n\n" * 7000)
    home = Document(id="home", title="Home", content="One shared support inbox.\n\n" * 100)
    plan = _readings(SourceCorpus.from_documents([changelog, home]), 14_000, 240_000)
    read = [item for batch in plan.batches for item in batch]
    from_log = sum(len(item.text) for item in read if item.document.id == "log")
    # The newest part of the long page is kept, the rest is reported, and the short page is untouched.
    assert 0 < from_log <= _EVIDENCE_DOCUMENT_CHARS
    assert read[0].document.id == "log" and read[0].part == 1
    assert plan.unread > 100_000
    assert sum(len(item.text) for item in read if item.document.id == "home") == len(home.content)

    alone = _readings(SourceCorpus.from_documents([changelog]), 14_000, 240_000)
    assert alone.unread == 0


def test_compact_retail_reads_each_product_heading_before_repeating_offers():
    site = "https://example.com"
    products = {
        "pouch": ("Tech Pouch", "The removable pouch holds a charging cable."),
        "tote": ("Daily Tote", "Dedicated padded compartment for a laptop."),
        "key-holder": ("Key Holder", "Carry 3–9 standard keys in a silent stack."),
    }
    documents = [Document(id="home", title="Home", source=f"{site}/", content="Organize daily gear.")]
    for slug, (title, mechanism) in products.items():
        content = ("Cart navigation and unrelated promotions.\n\n" * 550
                   + f"# {title}\n\n{mechanism}\n\n" + "More product details.\n\n" * 700)
        documents.append(Document(id=slug, title=title, source=f"{site}/products/{slug}", content=content))
    plan = _readings(SourceCorpus.from_documents(documents), 14_000, 28_000, balanced=True)
    assert len(plan.batches) == 2
    assert all(sum(len(item.text) for item in batch) <= 14_000 for batch in plan.batches)
    selected = [item for batch in plan.batches for item in batch]
    for slug, (title, mechanism) in products.items():
        assert any(item.document.id == slug and item.text.startswith(f"# {title}") and mechanism in item.text
                   for item in selected)
    assert all(item.text in item.document.content for item in selected)
    assert not any("Cart navigation" in item.text for item in selected)
    assert plan.unread == sum(len(doc.content) for doc in documents) - sum(len(item.text) for item in selected)
