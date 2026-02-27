import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "data", "returniq.db")

# DB version — bump this to force regeneration when schema/scale changes
DB_VERSION = "1.1"

# Synthetic data constants (SMB-appropriate scale)
NUM_ORDERS = 1200
NUM_SKUS = 60
NUM_VENDORS = 12
NUM_CATEGORIES = 10
RETURN_RATE = 0.15
UNMATCH_RATE = 0.08
DATE_START = "2024-07-01"
DATE_END = "2024-12-31"

CATEGORIES = [
    "Apparel", "Footwear", "Electronics", "Home & Kitchen",
    "Sports", "Beauty", "Toys", "Books", "Furniture", "Accessories"
]

CHANNELS = ["web", "mobile", "marketplace"]

NORMALIZED_REASONS = [
    "Fit", "Defect", "Not as described", "Changed mind",
    "Shipping damage", "Other"
]

DISPOSITIONS = ["restock", "refurbish", "liquidate", "scrap"]

GRADES = ["A", "B", "C", "D", "F"]
