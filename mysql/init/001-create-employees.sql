CREATE TABLE IF NOT EXISTS employees (
    id INT NOT NULL PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    email VARCHAR(255),
    department VARCHAR(255),
    salary DECIMAL(12, 2)
);
