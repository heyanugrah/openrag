from mcp.server import MCPServer
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from database import SessionLocal

# Create MCP server
mcp = MCPServer("RAG MCP Tool Server")

def serialize_employee(row):
    employee = dict(row)

    # Convert Decimal salary into a JSON-friendly string
    if employee.get("salary") is not None:
        employee["salary"] = str(employee["salary"])

    return employee


# TOOL 1: Get employee by ID
@mcp.tool()
def get_employee(employee_id: int) -> dict:
    """
    Retrieve an employee using their employee ID.
    """
    try:
        with SessionLocal() as db:

            result = db.execute(
                text("""
                    SELECT id, name, email, department, salary
                    FROM employees
                    WHERE id = :employee_id
                """),
                {"employee_id": employee_id}
            )

            employee = result.mappings().first()

            if employee is None:
                return {
                    "success": False,
                    "message": "Employee not found"
                }

            return {
                "success": True,
                "employee": serialize_employee(employee)
            }

    except SQLAlchemyError as e:
        return {
            "success": False,
            "message": str(e)
        }


if __name__ == "__main__":
    mcp.run(transport="stdio")