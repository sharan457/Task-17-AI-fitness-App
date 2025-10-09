"is_ready():", client.is_ready())

try:
    schema = client.schema.get()
    print("Schema classes:", [c["class"] for c in schema.get("classes", [])])
except Exception as e:
    print("Could not fetch schema:", e)

client.close()