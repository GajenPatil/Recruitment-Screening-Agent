// Fictional scores intentionally include a gap to demonstrate the report.
const syntheticScorePairs = [
    [55, 52], [63, 57], [68, 63], [72, 67], [76, 70], [79, 74],
    [82, 77], [85, 80], [88, 82], [91, 85], [95, 89], [100, 94],
];

const bands = [
    { label: '0–59', min: 0, max: 60 },
    { label: '60–74', min: 60, max: 75 },
    { label: '75–89', min: 75, max: 90 },
    { label: '90–100', min: 90, max: 101 },
];

function summarize(label, scores) {
    const sorted = [...scores].sort((a, b) => a - b);
    const count = sorted.length;
    const middle = Math.floor(count / 2);
    return {
        label,
        count,
        mean: sorted.reduce((sum, score) => sum + score, 0) / count,
        median: count % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2,
        distribution: bands.map(({ min, max }) => sorted.filter(score => score >= min && score < max).length),
    };
}

export function syntheticBiasAudit() {
    const groups = ['Group A', 'Group B'].map((label, index) => (
        summarize(label, syntheticScorePairs.map(pair => pair[index]))
    ));
    return {
        groups,
        bands: bands.map(band => band.label),
        meanGap: Math.abs(groups[0].mean - groups[1].mean),
    };
}