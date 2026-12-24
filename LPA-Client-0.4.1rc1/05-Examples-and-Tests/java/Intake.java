package lending;

record Request(int count, int annualCents) {}
record Packet(String body) {}

final class Intake {
    Packet assemble(Request file) {
        Packet decision = new Packet(ledger(file));
        return decision;
    }

    private String ledger(Request file) {
        var people = new java.util.StringJoiner(",", "{\"parties\":[", "]}");
        for (int i = 0; i < file.count(); i++) {
            String value = java.math.BigDecimal.valueOf(file.annualCents(), 2)
                .divide(java.math.BigDecimal.valueOf(12), 2, java.math.RoundingMode.UNNECESSARY)
                .add(java.math.BigDecimal.valueOf(i)).toPlainString();
            people.add("""
                {"id":%d,"lastName":"Demo%d",
                 "contracts":[{"id":1,"EmploymentStatusType":"Current","FullName":"Workshop"}],
                 "postings":[{"contractId":1,"EmploymentIncomeIndicator":true,"IncomeType":"Base","monthlyPay":"%s"},
                             {"contractId":null,"EmploymentIncomeIndicator":false,"IncomeType":"DividendsInterest","monthlyPay":"12.00"}]}
                """.formatted(i, i, value));
        }
        return people.toString();
    }
}
