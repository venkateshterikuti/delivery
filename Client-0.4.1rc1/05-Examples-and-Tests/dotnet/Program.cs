using Coop;
using System.Text.Json;
var file = new Case(int.Parse(args[0]), 492000);
var desk = new Desk();
var result = await desk.Review(file);
Console.WriteLine(JsonSerializer.Serialize(result));
