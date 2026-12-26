public class Stats {
    public static int max(int[] values) {
        int best = values[0];
        for (int v : values) {
            if (v > best) best = v;
        }
        return best;
    }

    public static double mean(int[] values) {
        int sum = 0;
        for (int v : values) sum += v;
        return (double) sum / values.length;
    }
}
