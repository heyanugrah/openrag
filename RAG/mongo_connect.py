from pymongo import MongoClient
from langgraph.checkpoint.mongodb import MongoDBSaver
import os

# 2. Connect to MongoDB (Local Docker or MongoDB Atlas in production)
mongo_client = MongoClient(os.getenv("MONGODB_URL"))

# 3. Initialize the memory saver
mongo_memory_saver = MongoDBSaver(mongo_client)