from diagnostics import run_diagnostics


class NetworkAnalyzer:
    def analyze(self, result):
        status = result.get("http_status")

        if (
            result.get("dns_ok")
            and result.get("tcp_ok")
            and result.get("tls_ok")
            and isinstance(status, int)
            and 200 <= status < 300
        ):
            return "AVAILABLE"

        return "UNAVAILABLE"

    def analyze_all(self, results):
        return [
            {
                "domain": result["domain"],
                "classification": self.analyze(result),
                "http_status": result.get("http_status"),
                "latency_ms": result.get("latency_ms"),
            }
            for result in results
        ]


if __name__ == "__main__":
    analyzer = NetworkAnalyzer()
    results = run_diagnostics()

    print("\n===== NETWORK ANALYSIS =====")

    for result in analyzer.analyze_all(results):
        print(f"{result['domain']}: {result['classification']}")

    print("\nANALYSIS COMPLETED")
