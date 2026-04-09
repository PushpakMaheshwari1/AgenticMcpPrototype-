import sqlite3

conn = sqlite3.connect('hitl.db')
cursor = conn.cursor()

# Create admin user (password is 'password' hashed with SHA256)
cursor.execute("""
    INSERT OR REPLACE INTO users (id, name, email, password_h, role, tenant_id, created_at) 
    VALUES (?, ?, ?, ?, ?, ?, ?)
""", ('admin001', 'Admin User', 'admin@test.com', '5e884898da28047151d0e56f8dc6292773603d0d6aabbdd62a11ef721d1542d8', 'admin', 'acme', '2024-01-01T00:00:00Z'))

# Create engineer user
cursor.execute("""
    INSERT OR REPLACE INTO users (id, name, email, password_h, role, tenant_id, created_at) 
    VALUES (?, ?, ?, ?, ?, ?, ?)
""", ('engineer001', 'Engineer User', 'engineer@test.com', '5e884898da28047151d0e56f8dc6292773603d0d6aabbdd62a11ef721d1542d8', 'engineer', 'acme', '2024-01-01T00:00:00Z'))

# Create senior user
cursor.execute("""
    INSERT OR REPLACE INTO users (id, name, email, password_h, role, tenant_id, created_at) 
    VALUES (?, ?, ?, ?, ?, ?, ?)
""", ('senior001', 'Senior User', 'senior@test.com', '5e884898da28047151d0e56f8dc6292773603d0d6aabbdd62a11ef721d1542d8', 'senior', 'acme', '2024-01-01T00:00:00Z'))

conn.commit()
print("Users created!")
print("- admin@test.com / password (admin)")
print("- engineer@test.com / password (engineer)")
print("- senior@test.com / password (senior)")
conn.close()