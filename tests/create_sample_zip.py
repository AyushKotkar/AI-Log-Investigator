"""
Script to generate a sample support package ZIP for testing.
Run: python tests/create_sample_zip.py
"""
import zipfile
from pathlib import Path


def create_sample_package():
    sample_dir = Path("tests/sample_data/logs")
    output_path = Path("tests/sample_data/support_package.zip")

    output_path.parent.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for log_file in sample_dir.glob("*"):
            if log_file.is_file():
                zf.write(log_file, f"logs/{log_file.name}")
                print(f"  Added: {log_file.name}")

        # Also create a nested ZIP (service-specific bundle)
        import io
        nested_buf = io.BytesIO()
        with zipfile.ZipFile(nested_buf, "w") as nested:
            api_gw_log = """\
2024-01-15T09:58:00Z INFO [APIGateway] Gateway started, routes=47
2024-01-15T10:00:00Z INFO [APIGateway] Request rate: 420 req/s
2024-01-15T10:00:26Z WARN [APIGateway] Upstream database-service timeout: /api/v1/orders
2024-01-15T10:00:27Z ERROR [APIGateway] 503 Service Unavailable: database-service
2024-01-15T10:00:30Z ERROR [APIGateway] Circuit breaker OPEN for database-service
2024-01-15T10:00:31Z ERROR [APIGateway] 503 Service Unavailable: auth-service (redis down)
2024-01-15T10:00:35Z CRITICAL [APIGateway] 75% of requests failing - system degraded
2024-01-15T10:01:00Z WARN [APIGateway] Circuit breaker HALF-OPEN for database-service
2024-01-15T10:02:00Z INFO [APIGateway] Circuit breaker CLOSED, service restored
2024-01-15T10:02:10Z INFO [APIGateway] Request rate back to normal: 380 req/s
"""
            nested.writestr("api-gateway.log", api_gw_log)
        nested_buf.seek(0)
        zf.writestr("nested/api-services.zip", nested_buf.read())
        print("  Added: nested/api-services.zip (with api-gateway.log inside)")

    print(f"\n✅ Sample support package created: {output_path}")
    print(f"   Size: {output_path.stat().st_size:,} bytes")
    return str(output_path)


if __name__ == "__main__":
    create_sample_package()
