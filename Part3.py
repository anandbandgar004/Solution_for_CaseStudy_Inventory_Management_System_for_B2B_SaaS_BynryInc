from flask import jsonify
from sqlalchemy import func, and_
from datetime import datetime, timedelta
from app import app, db
from models import Company, Warehouse, Inventory, Product, ProductType, Sale, Supplier, ProductSupplier

@app.route('/api/companies/<int:company_id>/alerts/low-stock', methods=['GET'])
def low_stock_alerts(company_id):
    # 1. Verify company exists
    company = Company.query.get(company_id)
    if not company:
        return jsonify({"error": f"Company {company_id} not found"}), 404

    # 2. Get all warehouses of this company
    warehouses = Warehouse.query.filter_by(company_id=company_id).all()
    if not warehouses:
        return jsonify({"alerts": [], "total_alerts": 0})

    warehouse_ids = [w.id for w in warehouses]

    # 3. Time windows
    seven_days_ago = datetime.utcnow() - timedelta(days=7)
    thirty_days_ago = datetime.utcnow() - timedelta(days=30)

    # Subquery: total sales per (product, warehouse) in last 7 days
    sales_7d = db.session.query(
        Sale.product_id,
        Sale.warehouse_id,
        func.sum(Sale.quantity_sold).label('total_sold_7d')
    ).filter(Sale.sold_at >= seven_days_ago
    ).group_by(Sale.product_id, Sale.warehouse_id).subquery()

    # Main query
    query = db.session.query(
        Product.id.label('product_id'),
        Product.name.label('product_name'),
        Product.sku,
        Warehouse.id.label('warehouse_id'),
        Warehouse.name.label('warehouse_name'),
        Inventory.quantity.label('current_stock'),
        func.coalesce(ProductType.low_stock_threshold, 10).label('threshold'),
        func.coalesce(sales_7d.c.total_sold_7d, 0).label('total_sold_7d'),
        Supplier.id.label('supplier_id'),
        Supplier.name.label('supplier_name'),
        Supplier.contact_email.label('supplier_email')
    ).join(
        Inventory, and_(
            Inventory.product_id == Product.id,
            Inventory.warehouse_id.in_(warehouse_ids)
        )
    ).join(
        Warehouse, Warehouse.id == Inventory.warehouse_id
    ).outerjoin(
        ProductType, Product.product_type_id == ProductType.id
    ).outerjoin(
        sales_7d, and_(
            sales_7d.c.product_id == Product.id,
            sales_7d.c.warehouse_id == Inventory.warehouse_id
        )
    ).outerjoin(
        ProductSupplier, and_(
            ProductSupplier.product_id == Product.id,
            ProductSupplier.is_primary == True
        )
    ).outerjoin(
        Supplier, Supplier.id == ProductSupplier.supplier_id
    ).filter(
        Inventory.quantity < func.coalesce(ProductType.low_stock_threshold, 10)
    ).filter(
        # Only products with at least one sale in last 30 days
        db.session.query(Sale)
        .filter(
            Sale.product_id == Product.id,
            Sale.warehouse_id == Inventory.warehouse_id,
            Sale.sold_at >= thirty_days_ago
        ).exists()
    )

    # Build response
    alerts = []
    for row in query:
        (product_id, product_name, sku, warehouse_id, warehouse_name,
         current_stock, threshold, total_sold_7d,
         supplier_id, supplier_name, supplier_email) = row

        days_until = None
        if total_sold_7d and total_sold_7d > 0:
            avg_daily = total_sold_7d / 7.0
            if avg_daily > 0:
                days_until = round(current_stock / avg_daily, 1)

        alerts.append({
            "product_id": product_id,
            "product_name": product_name,
            "sku": sku,
            "warehouse_id": warehouse_id,
            "warehouse_name": warehouse_name,
            "current_stock": current_stock,
            "threshold": threshold,
            "days_until_stockout": days_until,
            "supplier": {
                "id": supplier_id if supplier_id else None,
                "name": supplier_name if supplier_name else None,
                "contact_email": supplier_email if supplier_email else None
            }
        })

    return jsonify({
        "alerts": alerts,
        "total_alerts": len(alerts)
    }), 200