from scraper import detect_stock_status, extract_price


def test_stock_status_is_conservative():
    assert detect_stock_status("Sold out") == "out_of_stock"
    assert detect_stock_status("Add to cart") == "in_stock"
    assert detect_stock_status("Product detail") == "unknown"


def test_extract_price():
    assert extract_price("Price ¥12,600") == "¥12,600"
    assert extract_price("No price") is None
