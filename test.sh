#!/bin/bash
# 批量请求并计算P95延迟
URLs = ('http://127.0.0.1:5000/' 'http://localhost:8501')
URL=${URLs[0]}  # 选择要测试的URL
REQUESTS=100
DELAYS=()

echo "正在测试 $URL ..."
echo "请求次数: $REQUESTS"

for i in $(seq 1 $REQUESTS); do
    # 使用curl获取总时间
    TIME=$(curl -o /dev/null -s -w "%{time_total}\n" $URL)
    DELAYS+=($TIME)
    echo -ne "已完成: $i/$REQUESTS\r"
    sleep 0.1  # 避免过快请求
done

echo -e "\n\n延迟统计:"

# 转换为毫秒并排序
MILLISECONDS=($(printf '%s\n' "${DELAYS[@]}" | awk '{printf "%.2f\n", $1*1000}' | sort -n))

# 计算百分位数
calculate_percentile() {
    local percentile=$1
    local index=$(echo "(${#MILLISECONDS[@]} * $percentile / 100) - 1" | bc)
    index=${index%.*}
    echo ${MILLISECONDS[$index]:-0}
}

echo "最小值: ${MILLISECONDS[0]}ms"
echo "P50: $(calculate_percentile 50)ms"
echo "P75: $(calculate_percentile 75)ms"
echo "P90: $(calculate_percentile 90)ms"
echo "P95: $(calculate_percentile 95)ms"  # 这就是你要的P95
echo "P99: $(calculate_percentile 99)ms"
echo "最大值: ${MILLISECONDS[-1]}ms"
echo "平均值: $(echo "${MILLISECONDS[@]}" | awk '{sum+=$1} END {printf "%.2f\n", sum/NR}')ms"