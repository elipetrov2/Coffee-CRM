-- Coffee CRM Analytical Views

DROP VIEW IF EXISTS v_customer_loyalty_summary;
CREATE VIEW v_customer_loyalty_summary AS
WITH branch_visits AS (
    SELECT
        card_number,
        branch,
        COUNT(*) AS visit_count,
        MAX(transaction_ts) AS last_branch_ts,
        ROW_NUMBER() OVER (
            PARTITION BY card_number
            ORDER BY COUNT(*) DESC, MAX(transaction_ts) DESC
        ) AS rn
    FROM fact_transactions
    WHERE is_completed = 1 AND branch IS NOT NULL AND branch != ''
    GROUP BY card_number, branch
),
tx_agg AS (
    SELECT
        card_number,
        SUM(CASE WHEN is_completed = 1 THEN 1 ELSE 0 END) AS completed_orders,
        SUM(CASE WHEN is_completed = 0 THEN 1 ELSE 0 END) AS canceled_or_other_orders,
        ROUND(SUM(CASE WHEN is_completed = 1 AND total_amount > 0 THEN total_amount ELSE 0.0 END), 2) AS total_spend,
        ROUND(
            CASE
                WHEN SUM(CASE WHEN is_completed = 1 AND total_amount > 0 THEN 1 ELSE 0 END) > 0
                THEN SUM(CASE WHEN is_completed = 1 AND total_amount > 0 THEN total_amount ELSE 0.0 END)
                     / SUM(CASE WHEN is_completed = 1 AND total_amount > 0 THEN 1 ELSE 0 END)
                ELSE 0.0
            END,
            2
        ) AS avg_order_value,
        ROUND(SUM(CASE WHEN is_completed = 1 THEN total_items ELSE 0.0 END), 2) AS total_items_purchased,
        ROUND(SUM(points_earned), 2) AS total_points_earned,
        ROUND(SUM(points_redeemed), 2) AS total_points_redeemed,
        ROUND(MAX(0.0, SUM(net_points)), 2) AS available_points,
        MIN(CASE WHEN is_completed = 1 THEN transaction_date END) AS first_purchase_date,
        MAX(CASE WHEN is_completed = 1 THEN transaction_date END) AS last_purchase_date
    FROM fact_transactions
    GROUP BY card_number
)
SELECT
    c.card_number,
    c.internal_id,
    c.customer_name,
    c.join_date,
    c.branch AS home_branch,
    COALESCE(bv.branch, c.branch) AS favorite_branch,
    c.customer_group,
    c.mobile_phone,
    c.mobile_phone_e164,
    c.email,
    COALESCE(t.completed_orders, 0) AS completed_orders,
    COALESCE(t.canceled_or_other_orders, 0) AS canceled_or_other_orders,
    COALESCE(t.total_spend, 0.0) AS total_spend,
    COALESCE(t.avg_order_value, 0.0) AS avg_order_value,
    COALESCE(t.total_items_purchased, 0.0) AS total_items_purchased,
    COALESCE(t.total_points_earned, 0.0) AS total_points_earned,
    COALESCE(t.total_points_redeemed, 0.0) AS total_points_redeemed,
    COALESCE(t.available_points, 0.0) AS available_points,
    t.first_purchase_date,
    t.last_purchase_date
FROM dim_customers c
LEFT JOIN tx_agg t ON t.card_number = c.card_number
LEFT JOIN branch_visits bv ON bv.card_number = c.card_number AND bv.rn = 1;


DROP VIEW IF EXISTS v_branch_performance;
CREATE VIEW v_branch_performance AS
SELECT
    branch,
    COUNT(DISTINCT CASE WHEN is_completed = 1 THEN card_number END) AS active_members,
    SUM(CASE WHEN is_completed = 1 THEN 1 ELSE 0 END) AS completed_orders,
    SUM(CASE WHEN is_completed = 0 THEN 1 ELSE 0 END) AS canceled_orders,
    ROUND(SUM(CASE WHEN is_completed = 1 THEN total_amount ELSE 0.0 END), 2) AS gross_revenue_ils,
    ROUND(SUM(points_earned), 2) AS total_points_issued
FROM fact_transactions
GROUP BY branch
ORDER BY gross_revenue_ils DESC;
