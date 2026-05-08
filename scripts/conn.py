import os
import psycopg2
from dotenv import load_dotenv

# Load environment variables from .env
load_dotenv()

# Fetch variables
DATABASE_URL = os.getenv("DATABASE_URL")

# Connect to the database
try:
    print("Connecting...")
    connection = psycopg2.connect(DATABASE_URL, connect_timeout=5)
    
    # Create a cursor object
    cursor = connection.cursor()
    
    # Example: Run a simple query to verify connection
    cursor.execute("SELECT NOW();")
    db_time = cursor.fetchone()
    
    print("Connected successfully!")
    print(f"Database time: {db_time[0]}")
    
except Exception as e:
    print(f"Error: {e}")
    
finally:
    # Close the connection and cursor
    if 'cursor' in locals() and cursor:
        cursor.close()
    if 'connection' in locals() and connection:
        connection.close()
        print("Connection closed.")