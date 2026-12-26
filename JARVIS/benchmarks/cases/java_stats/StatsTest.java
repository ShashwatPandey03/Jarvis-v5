public class StatsTest {
    public static void main(String[] args) {
        check(Stats.max(new int[] {-5, -2, -9}) == -2, "max of negatives");
        check(Stats.mean(new int[] {1, 2}) == 1.5, "fractional mean");
    }

    private static void check(boolean ok, String name) {
        if (!ok) throw new AssertionError(name);
    }
}
