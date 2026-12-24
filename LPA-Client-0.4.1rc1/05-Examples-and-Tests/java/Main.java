package lending;
final class Main {
    
    public static void main(String[] args) {
        var desk = new Intake();
        var file = new Request(Integer.parseInt(args[0]), 7200000);
        var result=desk.assemble(file);
        System.out.println(result.body());
    }
}
