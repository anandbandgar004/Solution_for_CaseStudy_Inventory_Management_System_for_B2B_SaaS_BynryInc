from flask import request, jsonify
from decimal import Decimal
from sqlalchemy.exc import IntegrityError
from app import app, db
from models import Product, Inventory, Warehouse

@app.route('/api/products', methods=['POST'])
def create_product():
    data = request.get_json()
    
    # Validate request body exists
    if not data:
        return jsonify({"error": "Request body must be valid JSON"}), 400

    # Validate required fields
    required_fields = ['name', 'sku', 'price']
    missing = [f for f in required_fields if f not in data]
    if missing:
        return jsonify({"error": f"Missing fields: {missing}"}), 400

    # Validate price as Decimal
    try:
        price = Decimal(str(data['price']))
        if price <= 0:
            raise ValueError
    except:
        return jsonify({"error": "Price must be a positive decimal number"}), 400

    # SKU uniqueness check
    existing = Product.query.filter_by(sku=data['sku']).first()
    if existing:
        return jsonify({"error": f"SKU '{data['sku']}' already exists"}), 409

    # Warehouse existence check (if provided)
    warehouse_id = data.get('warehouse_id')
    if warehouse_id:
        warehouse = Warehouse.query.get(warehouse_id)
        if not warehouse:
            return jsonify({"error": "Invalid warehouse_id"}), 400

    try:
        # Create product (no warehouse_id inside Product)
        product = Product(
            name=data['name'],
            sku=data['sku'],
            price=price,
            description=data.get('description')  # optional
        )
        db.session.add(product)
        db.session.flush()  # get product.id without committing

        # Create inventory only if warehouse is given
        if warehouse_id:
            initial_qty = data.get('initial_quantity', 0)
            try:
                initial_qty = int(initial_qty)
                if initial_qty < 0:
                    raise ValueError
            except:
                return jsonify({"error": "initial_quantity must be a non‑negative integer"}), 400

            inventory = Inventory(
                product_id=product.id,
                warehouse_id=warehouse_id,
                quantity=initial_qty
            )
            db.session.add(inventory)

        # Single commit – atomic transaction
        db.session.commit()
        return jsonify({
            "message": "Product created",
            "product_id": product.id
        }), 201

    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Database integrity error (e.g., duplicate SKU or invalid reference)"}), 400
    except Exception as e:
        db.session.rollback()
        # Log full error for debugging (not exposed to user)
        app.logger.error(f"Product creation failed: {e}")
        return jsonify({"error": "Internal server error"}), 500