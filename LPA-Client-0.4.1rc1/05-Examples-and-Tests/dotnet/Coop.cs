using Microsoft.AspNetCore.Mvc;
using System.Globalization;

namespace Coop;
public record Case(int Size, int PeriodCents);
public record Assignment(int Key, string EmploymentStatusType, string FullName);
public record Credit(int? AssignmentKey, bool HasEmployer, string CreditKind, string NetAmount);
public record Signer(int Key, Assignment[] Placements, Credit[] Credits, string FirstName);
public record Security(string AssetType, string AssetCashOrMarketValueAmount, int[] Owners);
public record Package(Signer[] Signers, Security[] Accounts);

public sealed class Desk
{
    [HttpPost]
    public async Task<Package> Review(Case file)
    {
        Package result = await Build(file);
        return result;
    }

    private Task<Package> Build(Case file)
    {
        var ids = Enumerable.Range(1, file.Size).ToArray();
        var rows = ids.Select(id => new Signer(id, new[] {new Assignment(7, "Current", "Fabrication")},
            new[] {new Credit(7, true, "Base", (file.PeriodCents / 100m + id).ToString("F2", CultureInfo.InvariantCulture)),
                   new Credit(null, false, "DividendsInterest", "41.00")}, "Demo" + id)).ToArray();
        return Task.FromResult(new Package(rows, new[] { new Security("SavingsAccount", "3100.00", ids) }));
    }
}
