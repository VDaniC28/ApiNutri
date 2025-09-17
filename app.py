from flask import Flask, request, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from flask_cors import CORS
import jwt
import datetime
from functools import wraps
import os
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.exc import IntegrityError
from dotenv import load_dotenv
import google.generativeai as genai
from supabase import create_client, Client
import json

load_dotenv()

from flask_migrate import Migrate

app = Flask(__name__)
CORS(app)

app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv("DATABASE_URL")

if not app.config['SQLALCHEMY_DATABASE_URI']:
    raise ValueError("¡ERROR: La variable DATABASE_URL no está configurada en el entorno!")

app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
migrate = Migrate(app, db)

# Configuración de Supabase
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

# Configuración de JWT
app.config['SECRET_KEY'] = os.getenv("FLASK_SECRET_KEY")

if app.config['SECRET_KEY'] == 'f6b378638dea7e55746df18264c997e571d0e502bd00f9bb' and not app.debug:
    raise ValueError("¡ERROR: La FLASK_SECRET_KEY no está configurada como variable de entorno en modo de producción!")

# Configuración de Gemini AI
GEMINI_API_KEY = os.environ.get('GEMINI_API_KEY')
if not GEMINI_API_KEY:
    raise ValueError("¡ERROR: La GEMINI_API_KEY no está configurada como variable de entorno!")

genai.configure(api_key=os.getenv("GEMINI_API_KEY"))

# Inicializar el modelo Gemini
try:
    model = genai.GenerativeModel('gemini-2.0-flash-exp')
    print("Modelo Gemini 2.0 Flash inicializado correctamente")
except Exception as e:
    print(f"Error al inicializar Gemini: {e}")
    model = None

# --- Modelos existentes ---
class User(db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.datetime.utcnow)

    def __repr__(self):
        return f"<User {self.email}>"

class UserProfile(db.Model):
    __tablename__ = 'user_profiles'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, unique=True)
    first_name = db.Column(db.String(100), nullable=True)
    last_name = db.Column(db.String(100), nullable=True)
    gender = db.Column(db.String(20), nullable=True)
    birth_date = db.Column(db.Date, nullable=True)
    address = db.Column(db.Text, nullable=True)
    phone = db.Column(db.String(20), nullable=True)
    occupation = db.Column(db.String(100), nullable=True)
    marital_status = db.Column(db.String(20), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    user = db.relationship('User', backref=db.backref('profile', uselist=False))

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'first_name': self.first_name,
            'last_name': self.last_name,
            'gender': self.gender,
            'birth_date': self.birth_date.isoformat() if self.birth_date else None,
            'address': self.address,
            'phone': self.phone,
            'occupation': self.occupation,
            'marital_status': self.marital_status,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None
        }

    def __repr__(self):
        return f"<UserProfile {self.first_name} {self.last_name}>"

class ChildDiagnostic(db.Model):
    __tablename__ = 'child_diagnostics'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    
    # Datos del niño/niña
    nombres = db.Column(db.String(100), nullable=False)
    apellidos = db.Column(db.String(100), nullable=False)
    fecha_nacimiento = db.Column(db.Date, nullable=False)
    sexo = db.Column(db.String(1), nullable=False)  # 'H' o 'M'
    
    # Datos antropométricos
    peso = db.Column(db.Float, nullable=False)  # en kg
    talla = db.Column(db.Float, nullable=False)  # en metros
    edad_meses = db.Column(db.Integer, nullable=False)
    edad_anos = db.Column(db.Float, nullable=False)
    imc = db.Column(db.Float, nullable=False)
    
    # Resultados del diagnóstico
    valoracion_talla_edad = db.Column(db.String(50), nullable=False)
    valoracion_imc_talla = db.Column(db.String(50), nullable=False)
    
    # NUEVO: Recomendaciones de IA
    ai_recommendations = db.Column(db.Text, nullable=True)  # JSON string con recomendaciones
    ai_generated_at = db.Column(db.DateTime, nullable=True)
    
    # Metadatos
    created_at = db.Column(db.DateTime, default=datetime.datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)
    
    user = db.relationship('User', backref=db.backref('child_diagnostics', lazy=True))

    def to_dict(self):
        ai_recs = None
        if self.ai_recommendations:
            try:
                ai_recs = json.loads(self.ai_recommendations)
            except json.JSONDecodeError:
                ai_recs = {"error": "Error al parsear recomendaciones"}
        
        return {
            'id': self.id,
            'user_id': self.user_id,
            'nombres': self.nombres,
            'apellidos': self.apellidos,
            'fecha_nacimiento': self.fecha_nacimiento.isoformat(),
            'sexo': self.sexo,
            'peso': self.peso,
            'talla': self.talla,
            'edad_meses': self.edad_meses,
            'edad_anos': self.edad_anos,
            'imc': self.imc,
            'valoracion_talla_edad': self.valoracion_talla_edad,
            'valoracion_imc_talla': self.valoracion_imc_talla,
            'ai_recommendations': ai_recs,
            'ai_generated_at': self.ai_generated_at.isoformat() if self.ai_generated_at else None,
            'created_at': self.created_at.isoformat(),
            'updated_at': self.updated_at.isoformat()
        }

    def __repr__(self):
        return f"<ChildDiagnostic {self.nombres} {self.apellidos}>"

# --- Función para generar recomendaciones con IA ---
def generate_ai_recommendations(diagnostic_data):
    """
    Genera recomendaciones usando Gemini AI basadas en los datos del diagnóstico
    """
    if not model:
        return {"error": "Modelo de IA no disponible"}
    
    try:
        # Crear prompt detallado para el diagnóstico nutricional infantil
        prompt = f"""
        Como especialista en nutrición infantil, analiza los siguientes datos antropométricos y proporciona recomendaciones específicas:

        DATOS DEL PACIENTE:
        - Nombre: {diagnostic_data['nombres']} {diagnostic_data['apellidos']}
        - Edad: {diagnostic_data['edad_anos']} años ({diagnostic_data['edad_meses']} meses)
        - Sexo: {'Masculino' if diagnostic_data['sexo'] == 'H' else 'Femenino'}
        - Peso: {diagnostic_data['peso']} kg
        - Talla: {diagnostic_data['talla']} m
        - IMC: {diagnostic_data['imc']}
        
        EVALUACIONES NUTRICIONALES:
        - Valoración Talla/Edad: {diagnostic_data['valoracion_talla_edad']}
        - Valoración IMC/Talla: {diagnostic_data['valoracion_imc_talla']}

        Por favor, proporciona un análisis estructurado en formato JSON con las siguientes secciones:

        {{
          "analisis_general": "Análisis general del estado nutricional del menor",
          "estado_nutricional": "Clasificación del estado nutricional actual",
          "areas_atencion": ["Lista de áreas que requieren atención especial"],
          "recomendaciones_alimentarias": {{
            "alimentos_recomendados": ["Lista de alimentos específicos recomendados"],
            "alimentos_evitar": ["Lista de alimentos a evitar o limitar"],
            "frecuencia_comidas": "Recomendación sobre frecuencia de alimentación"
          }},
          "recomendaciones_actividad": {{
            "tipo_actividad": "Tipo de actividad física recomendada",
            "duracion": "Duración recomendada de actividad",
            "frecuencia": "Frecuencia semanal recomendada"
          }},
          "seguimiento": {{
            "proxima_evaluacion": "Cuándo debe ser la próxima evaluación",
            "parametros_monitorear": ["Parámetros específicos a monitorear"],
            "signos_alarma": ["Signos de alarma que requieren atención médica inmediata"]
          }},
          "recomendaciones_familiares": ["Consejos específicos para la familia"],
          "observaciones_importantes": "Observaciones adicionales importantes"
        }}

        IMPORTANTE: Responde ÚNICAMENTE con el JSON válido, sin texto adicional antes o después.
        """

        # Generar contenido con Gemini
        response = model.generate_content(prompt)
        
        if not response or not response.text:
            return {"error": "No se pudo generar respuesta de la IA"}
        
        # Intentar parsear la respuesta JSON
        try:
            # Limpiar la respuesta en caso de que tenga markdown
            clean_response = response.text.strip()
            if clean_response.startswith('```json'):
                clean_response = clean_response[7:]
            if clean_response.endswith('```'):
                clean_response = clean_response[:-3]
            
            ai_recommendations = json.loads(clean_response.strip())
            return ai_recommendations
            
        except json.JSONDecodeError as e:
            print(f"Error parsing JSON from AI response: {e}")
            print(f"Raw response: {response.text}")
            return {
                "error": "Error al procesar respuesta de IA",
                "raw_response": response.text[:500]  # Primeros 500 caracteres para debug
            }
            
    except Exception as e:
        print(f"Error generating AI recommendations: {e}")
        return {"error": f"Error al generar recomendaciones: {str(e)}"}

# --- Rutas existentes (mantenidas igual) ---
@app.route('/')
def index():
    return jsonify({"message": "API de autenticación de usuarios funcionando con PostgreSQL!"})

@app.route('/signup', methods=['POST'])
def signup():
    data = request.get_json()

    if not data:
        return jsonify({"message": "No se proporcionaron datos en la solicitud."}), 400

    name = data.get('name')
    email = data.get('email')
    password = data.get('password')

    if not name or not email or not password:
        return jsonify({"message": "Faltan campos obligatorios: nombre, email o contraseña."}), 400

    if '@' not in email or '.' not in email:
        return jsonify({"message": "Formato de correo electrónico inválido."}), 400

    hashed_password = generate_password_hash(password)

    new_user = User(name=name, email=email, password_hash=hashed_password)

    try:
        db.session.add(new_user)
        db.session.commit()
        print(f"Usuario registrado en PostgreSQL: {name} ({email})")
        return jsonify({"message": "Usuario registrado exitosamente!", "user": {"email": email, "name": name}}), 201
    except IntegrityError:
        db.session.rollback()
        return jsonify({"message": "El correo electrónico ya está registrado."}), 409
    except Exception as e:
        db.session.rollback()
        return jsonify({"message": f"Error al registrar usuario: {str(e)}"}), 500

@app.route('/login', methods=['POST'])
def login():
    data = request.get_json()

    if not data:
        return jsonify({"message": "No se proporcionaron datos en la solicitud."}), 400

    email = data.get('email')
    password = data.get('password')

    if not email or not password:
        return jsonify({"message": "Faltan campos obligatorios: email o contraseña."}), 400

    user = User.query.filter_by(email=email).first()

    if not user or not check_password_hash(user.password_hash, password):
        return jsonify({"message": "Credenciales inválidas."}), 401

    token_payload = {
        'user_id': user.id,
        'email': user.email,
        'exp': datetime.datetime.utcnow() + datetime.timedelta(hours=24)
    }
    token = jwt.encode(token_payload, app.config['SECRET_KEY'], algorithm='HS256')

    print(f"Usuario {user.email} ha iniciado sesión exitosamente. Token generado.")
    return jsonify({
        "message": "Inicio de sesión exitoso!",
        "token": token,
        "user": {
            "id": user.id,
            "email": user.email,
            "name": user.name
        }
    }), 200

# Decorador para proteger rutas con JWT
def token_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        token = None
        if 'Authorization' in request.headers:
            token = request.headers['Authorization'].split(" ")[1]

        if not token:
            return jsonify({"message": "Token de autenticación faltante."}), 401

        try:
            data = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'])
            current_user_id = data['user_id']
            current_user_email = data['email']
        except jwt.ExpiredSignatureError:
            return jsonify({"message": "Token expirado. Por favor, inicia sesión de nuevo."}), 401
        except jwt.InvalidTokenError:
            return jsonify({"message": "Token inválido."}), 401
        except Exception as e:
            return jsonify({"message": f"Error al procesar el token: {str(e)}"}), 401

        return f(current_user_id, *args, **kwargs)
    return decorated

@app.route('/protected', methods=['GET'])
@token_required
def protected_route(current_user_id):
    user = User.query.get(current_user_id)
    user_name = user.name if user else 'Usuario'
    return jsonify({"message": f"¡Bienvenido, {user_name}! Has accedido a una ruta protegida con PostgreSQL."}), 200

# --- Rutas para perfil (mantenidas igual) ---
@app.route('/profile', methods=['GET'])
@token_required
def get_profile(current_user_id):
    try:
        user = User.query.get(current_user_id)
        if not user:
            return jsonify({"message": "Usuario no encontrado."}), 404

        profile = UserProfile.query.filter_by(user_id=current_user_id).first()

        if not profile:
            profile = UserProfile(user_id=current_user_id)
            db.session.add(profile)
            db.session.commit()

        profile_data = profile.to_dict()
        profile_data['email'] = user.email

        return jsonify({
            "message": "Perfil obtenido exitosamente.",
            "profile": profile_data
        }), 200

    except Exception as e:
        return jsonify({"message": f"Error al obtener el perfil: {str(e)}"}), 500

@app.route('/profile', methods=['PUT'])
@token_required
def update_profile(current_user_id):
    try:
        data = request.get_json()

        if not data:
            return jsonify({"message": "No se proporcionaron datos en la solicitud."}), 400

        user = User.query.get(current_user_id)
        if not user:
            return jsonify({"message": "Usuario no encontrado."}), 404

        profile = UserProfile.query.filter_by(user_id=current_user_id).first()
        if not profile:
            profile = UserProfile(user_id=current_user_id)

        if 'first_name' in data:
            profile.first_name = data['first_name']
        if 'last_name' in data:
            profile.last_name = data['last_name']
        if 'gender' in data:
            profile.gender = data['gender']
        if 'birth_date' in data:
            if data['birth_date']:
                try:
                    profile.birth_date = datetime.datetime.strptime(data['birth_date'], '%Y-%m-%d').date()
                except ValueError:
                    return jsonify({"message": "Formato de fecha inválido. Use YYYY-MM-DD"}), 400
            else:
                profile.birth_date = None
        if 'address' in data:
            profile.address = data['address']
        if 'phone' in data:
            profile.phone = data['phone']
        if 'occupation' in data:
            profile.occupation = data['occupation']
        if 'marital_status' in data:
            profile.marital_status = data['marital_status']

        profile.updated_at = datetime.datetime.utcnow()

        db.session.add(profile)
        db.session.commit()

        profile_data = profile.to_dict()
        profile_data['email'] = user.email

        return jsonify({
            "message": "Perfil actualizado exitosamente.",
            "profile": profile_data
        }), 200

    except Exception as e:
        db.session.rollback()
        return jsonify({"message": f"Error al actualizar el perfil: {str(e)}"}), 500

@app.route('/profile', methods=['POST'])
@token_required
def create_profile(current_user_id):
    try:
        data = request.get_json()

        if not data:
            return jsonify({"message": "No se proporcionaron datos en la solicitud."}), 400

        user = User.query.get(current_user_id)
        if not user:
            return jsonify({"message": "Usuario no encontrado."}), 404

        existing_profile = UserProfile.query.filter_by(user_id=current_user_id).first()
        if existing_profile:
            return jsonify({"message": "El usuario ya tiene un perfil. Use PUT para actualizar."}), 409

        profile = UserProfile(user_id=current_user_id)

        profile.first_name = data.get('first_name')
        profile.last_name = data.get('last_name')
        profile.gender = data.get('gender')

        if data.get('birth_date'):
            try:
                profile.birth_date = datetime.datetime.strptime(data['birth_date'], '%Y-%m-%d').date()
            except ValueError:
                return jsonify({"message": "Formato de fecha inválido. Use YYYY-MM-DD"}), 400

        profile.address = data.get('address')
        profile.phone = data.get('phone')
        profile.occupation = data.get('occupation')
        profile.marital_status = data.get('marital_status')

        db.session.add(profile)
        db.session.commit()

        profile_data = profile.to_dict()
        profile_data['email'] = user.email

        return jsonify({
            "message": "Perfil creado exitosamente.",
            "profile": profile_data
        }), 201

    except Exception as e:
        db.session.rollback()
        return jsonify({"message": f"Error al crear el perfil: {str(e)}"}), 500

# --- RUTAS PARA DIAGNÓSTICOS CON IA ---

@app.route('/diagnostics', methods=['POST'])
@token_required
def create_diagnostic(current_user_id):
    try:
        data = request.get_json()

        if not data:
            return jsonify({"message": "No se proporcionaron datos en la solicitud."}), 400

        # Validar campos requeridos
        required_fields = ['nombres', 'apellidos', 'fecha_nacimiento', 'sexo', 'peso', 'talla', 
                          'edad_meses', 'edad_anos', 'imc', 'valoracion_talla_edad', 'valoracion_imc_talla']
        
        for field in required_fields:
            if field not in data or data[field] is None:
                return jsonify({"message": f"Campo requerido faltante: {field}"}), 400

        # Validar sexo
        if data['sexo'] not in ['H', 'M']:
            return jsonify({"message": "El sexo debe ser 'H' (Hombre) o 'M' (Mujer)."}), 400

        # Validar y convertir fecha de nacimiento
        try:
            fecha_nacimiento = datetime.datetime.strptime(data['fecha_nacimiento'], '%Y-%m-%d').date()
        except ValueError:
            return jsonify({"message": "Formato de fecha inválido. Use YYYY-MM-DD"}), 400

        # Validar valores numéricos
        try:
            peso = float(data['peso'])
            talla = float(data['talla'])
            edad_meses = int(data['edad_meses'])
            edad_anos = float(data['edad_anos'])
            imc = float(data['imc'])
        except (ValueError, TypeError):
            return jsonify({"message": "Los valores de peso, talla, edad y IMC deben ser numéricos."}), 400

        # Validar rangos
        if peso <= 0 or talla <= 0 or edad_meses < 0 or edad_anos < 0 or imc <= 0:
            return jsonify({"message": "Los valores numéricos deben ser positivos."}), 400

        # Crear nuevo diagnóstico
        diagnostic = ChildDiagnostic(
            user_id=current_user_id,
            nombres=data['nombres'].strip(),
            apellidos=data['apellidos'].strip(),
            fecha_nacimiento=fecha_nacimiento,
            sexo=data['sexo'],
            peso=peso,
            talla=talla,
            edad_meses=edad_meses,
            edad_anos=edad_anos,
            imc=imc,
            valoracion_talla_edad=data['valoracion_talla_edad'].strip(),
            valoracion_imc_talla=data['valoracion_imc_talla'].strip()
        )

        # Generar recomendaciones de IA
        ai_recommendations = generate_ai_recommendations(data)
        diagnostic.ai_recommendations = json.dumps(ai_recommendations, ensure_ascii=False)
        diagnostic.ai_generated_at = datetime.datetime.utcnow()

        db.session.add(diagnostic)
        db.session.commit()

        return jsonify({
            "message": "Diagnóstico creado exitosamente con recomendaciones de IA.",
            "diagnostic": diagnostic.to_dict()
        }), 201

    except Exception as e:
        db.session.rollback()
        return jsonify({"message": f"Error al crear el diagnóstico: {str(e)}"}), 500

@app.route('/diagnostics/<int:diagnostic_id>/generate-recommendations', methods=['POST'])
@token_required
def generate_recommendations(current_user_id, diagnostic_id):
    """
    Endpoint para generar nuevas recomendaciones de IA para un diagnóstico existente
    """
    try:
        diagnostic = ChildDiagnostic.query.filter_by(
            id=diagnostic_id, user_id=current_user_id
        ).first()

        if not diagnostic:
            return jsonify({"message": "Diagnóstico no encontrado."}), 404

        # Preparar datos para la IA
        diagnostic_data = {
            'nombres': diagnostic.nombres,
            'apellidos': diagnostic.apellidos,
            'edad_anos': diagnostic.edad_anos,
            'edad_meses': diagnostic.edad_meses,
            'sexo': diagnostic.sexo,
            'peso': diagnostic.peso,
            'talla': diagnostic.talla,
            'imc': diagnostic.imc,
            'valoracion_talla_edad': diagnostic.valoracion_talla_edad,
            'valoracion_imc_talla': diagnostic.valoracion_imc_talla
        }

        # Generar nuevas recomendaciones
        ai_recommendations = generate_ai_recommendations(diagnostic_data)
        
        # Actualizar el diagnóstico
        diagnostic.ai_recommendations = json.dumps(ai_recommendations, ensure_ascii=False)
        diagnostic.ai_generated_at = datetime.datetime.utcnow()
        diagnostic.updated_at = datetime.datetime.utcnow()

        db.session.commit()

        return jsonify({
            "message": "Recomendaciones de IA generadas exitosamente.",
            "diagnostic": diagnostic.to_dict()
        }), 200

    except Exception as e:
        db.session.rollback()
        return jsonify({"message": f"Error al generar recomendaciones: {str(e)}"}), 500

@app.route('/diagnostics', methods=['GET'])
@token_required
def get_diagnostics(current_user_id):
    try:
        nombres = request.args.get('nombres', '').strip()
        apellidos = request.args.get('apellidos', '').strip()
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 10, type=int)

        if page < 1:
            page = 1
        if per_page < 1 or per_page > 100:
            per_page = 10

        query = ChildDiagnostic.query.filter_by(user_id=current_user_id)

        if nombres:
            query = query.filter(ChildDiagnostic.nombres.ilike(f'%{nombres}%'))
        if apellidos:
            query = query.filter(ChildDiagnostic.apellidos.ilike(f'%{apellidos}%'))

        query = query.order_by(ChildDiagnostic.created_at.desc())

        diagnostics_paginated = query.paginate(
            page=page, per_page=per_page, error_out=False
        )

        diagnostics_data = [diagnostic.to_dict() for diagnostic in diagnostics_paginated.items]

        return jsonify({
            "message": "Diagnósticos obtenidos exitosamente.",
            "diagnostics": diagnostics_data,
            "pagination": {
                "page": page,
                "per_page": per_page,
                "total": diagnostics_paginated.total,
                "pages": diagnostics_paginated.pages,
                "has_next": diagnostics_paginated.has_next,
                "has_prev": diagnostics_paginated.has_prev
            }
        }), 200

    except Exception as e:
        return jsonify({"message": f"Error al obtener los diagnósticos: {str(e)}"}), 500

@app.route('/diagnostics/<int:diagnostic_id>', methods=['GET'])
@token_required
def get_diagnostic(current_user_id, diagnostic_id):
    try:
        diagnostic = ChildDiagnostic.query.filter_by(
            id=diagnostic_id, user_id=current_user_id
        ).first()

        if not diagnostic:
            return jsonify({"message": "Diagnóstico no encontrado."}), 404

        return jsonify({
            "message": "Diagnóstico obtenido exitosamente.",
            "diagnostic": diagnostic.to_dict()
        }), 200

    except Exception as e:
        return jsonify({"message": f"Error al obtener el diagnóstico: {str(e)}"}), 500

@app.route('/diagnostics/<int:diagnostic_id>', methods=['PUT'])
@token_required
def update_diagnostic(current_user_id, diagnostic_id):
    try:
        data = request.get_json()

        if not data:
            return jsonify({"message": "No se proporcionaron datos en la solicitud."}), 400

        diagnostic = ChildDiagnostic.query.filter_by(
            id=diagnostic_id, user_id=current_user_id
        ).first()

        if not diagnostic:
            return jsonify({"message": "Diagnóstico no encontrado."}), 404

        # Variable para determinar si se deben regenerar las recomendaciones
        should_regenerate_ai = False

        # Actualizar campos si se proporcionan
        if 'nombres' in data:
            diagnostic.nombres = data['nombres'].strip()
        if 'apellidos' in data:
            diagnostic.apellidos = data['apellidos'].strip()
        if 'fecha_nacimiento' in data:
            try:
                diagnostic.fecha_nacimiento = datetime.datetime.strptime(data['fecha_nacimiento'], '%Y-%m-%d').date()
            except ValueError:
                return jsonify({"message": "Formato de fecha inválido. Use YYYY-MM-DD"}), 400
        if 'sexo' in data:
            if data['sexo'] not in ['H', 'M']:
                return jsonify({"message": "El sexo debe ser 'H' (Hombre) o 'M' (Mujer)."}), 400
            diagnostic.sexo = data['sexo']
            should_regenerate_ai = True
        if 'peso' in data:
            try:
                peso = float(data['peso'])
                if peso <= 0:
                    return jsonify({"message": "El peso debe ser mayor a 0."}), 400
                diagnostic.peso = peso
                should_regenerate_ai = True
            except (ValueError, TypeError):
                return jsonify({"message": "El peso debe ser un número válido."}), 400
        if 'talla' in data:
            try:
                talla = float(data['talla'])
                if talla <= 0:
                    return jsonify({"message": "La talla debe ser mayor a 0."}), 400
                diagnostic.talla = talla
                should_regenerate_ai = True
            except (ValueError, TypeError):
                return jsonify({"message": "La talla debe ser un número válido."}), 400
        if 'edad_meses' in data:
            try:
                edad_meses = int(data['edad_meses'])
                if edad_meses < 0:
                    return jsonify({"message": "La edad en meses no puede ser negativa."}), 400
                diagnostic.edad_meses = edad_meses
                should_regenerate_ai = True
            except (ValueError, TypeError):
                return jsonify({"message": "La edad en meses debe ser un número entero válido."}), 400
        if 'edad_anos' in data:
            try:
                edad_anos = float(data['edad_anos'])
                if edad_anos < 0:
                    return jsonify({"message": "La edad en años no puede ser negativa."}), 400
                diagnostic.edad_anos = edad_anos
                should_regenerate_ai = True
            except (ValueError, TypeError):
                return jsonify({"message": "La edad en años debe ser un número válido."}), 400
        if 'imc' in data:
            try:
                imc = float(data['imc'])
                if imc <= 0:
                    return jsonify({"message": "El IMC debe ser mayor a 0."}), 400
                diagnostic.imc = imc
                should_regenerate_ai = True
            except (ValueError, TypeError):
                return jsonify({"message": "El IMC debe ser un número válido."}), 400
        if 'valoracion_talla_edad' in data:
            diagnostic.valoracion_talla_edad = data['valoracion_talla_edad'].strip()
            should_regenerate_ai = True
        if 'valoracion_imc_talla' in data:
            diagnostic.valoracion_imc_talla = data['valoracion_imc_talla'].strip()
            should_regenerate_ai = True

        # Regenerar recomendaciones de IA si hay cambios relevantes
        if should_regenerate_ai:
            diagnostic_data = {
                'nombres': diagnostic.nombres,
                'apellidos': diagnostic.apellidos,
                'edad_anos': diagnostic.edad_anos,
                'edad_meses': diagnostic.edad_meses,
                'sexo': diagnostic.sexo,
                'peso': diagnostic.peso,
                'talla': diagnostic.talla,
                'imc': diagnostic.imc,
                'valoracion_talla_edad': diagnostic.valoracion_talla_edad,
                'valoracion_imc_talla': diagnostic.valoracion_imc_talla
            }
            
            ai_recommendations = generate_ai_recommendations(diagnostic_data)
            diagnostic.ai_recommendations = json.dumps(ai_recommendations, ensure_ascii=False)
            diagnostic.ai_generated_at = datetime.datetime.utcnow()

        # Actualizar timestamp
        diagnostic.updated_at = datetime.datetime.utcnow()

        db.session.commit()

        message = "Diagnóstico actualizado exitosamente."
        if should_regenerate_ai:
            message += " Las recomendaciones de IA han sido regeneradas."

        return jsonify({
            "message": message,
            "diagnostic": diagnostic.to_dict()
        }), 200

    except Exception as e:
        db.session.rollback()
        return jsonify({"message": f"Error al actualizar el diagnóstico: {str(e)}"}), 500

@app.route('/diagnostics/<int:diagnostic_id>', methods=['DELETE'])
@token_required
def delete_diagnostic(current_user_id, diagnostic_id):
    try:
        diagnostic = ChildDiagnostic.query.filter_by(
            id=diagnostic_id, user_id=current_user_id
        ).first()

        if not diagnostic:
            return jsonify({"message": "Diagnóstico no encontrado."}), 404

        db.session.delete(diagnostic)
        db.session.commit()

        return jsonify({
            "message": "Diagnóstico eliminado exitosamente."
        }), 200

    except Exception as e:
        db.session.rollback()
        return jsonify({"message": f"Error al eliminar el diagnóstico: {str(e)}"}), 500

# --- NUEVA RUTA PARA OBTENER SOLO LAS RECOMENDACIONES ---
@app.route('/diagnostics/<int:diagnostic_id>/recommendations', methods=['GET'])
@token_required
def get_recommendations(current_user_id, diagnostic_id):
    """
    Endpoint para obtener solo las recomendaciones de IA de un diagnóstico específico
    """
    try:
        diagnostic = ChildDiagnostic.query.filter_by(
            id=diagnostic_id, user_id=current_user_id
        ).first()

        if not diagnostic:
            return jsonify({"message": "Diagnóstico no encontrado."}), 404

        if not diagnostic.ai_recommendations:
            return jsonify({
                "message": "Este diagnóstico no tiene recomendaciones de IA generadas.",
                "recommendations": None
            }), 200

        try:
            recommendations = json.loads(diagnostic.ai_recommendations)
            return jsonify({
                "message": "Recomendaciones obtenidas exitosamente.",
                "recommendations": recommendations,
                "generated_at": diagnostic.ai_generated_at.isoformat() if diagnostic.ai_generated_at else None,
                "diagnostic_info": {
                    "nombres": diagnostic.nombres,
                    "apellidos": diagnostic.apellidos,
                    "edad_anos": diagnostic.edad_anos,
                    "sexo": "Masculino" if diagnostic.sexo == 'H' else "Femenino"
                }
            }), 200
        except json.JSONDecodeError:
            return jsonify({
                "message": "Error al procesar las recomendaciones almacenadas.",
                "recommendations": None
            }), 500

    except Exception as e:
        return jsonify({"message": f"Error al obtener las recomendaciones: {str(e)}"}), 500

# --- RUTA PARA ESTADÍSTICAS DE DIAGNÓSTICOS ---
@app.route('/diagnostics/stats', methods=['GET'])
@token_required
def get_diagnostic_stats(current_user_id):
    """
    Endpoint para obtener estadísticas de los diagnósticos del usuario
    """
    try:
        diagnostics = ChildDiagnostic.query.filter_by(user_id=current_user_id).all()
        
        total_diagnostics = len(diagnostics)
        
        if total_diagnostics == 0:
            return jsonify({
                "message": "No hay diagnósticos para mostrar estadísticas.",
                "stats": {
                    "total_diagnostics": 0,
                    "by_gender": {"masculino": 0, "femenino": 0},
                    "by_age_group": {},
                    "by_nutritional_status": {},
                    "with_ai_recommendations": 0
                }
            }), 200

        # Estadísticas por sexo
        gender_stats = {"masculino": 0, "femenino": 0}
        
        # Estadísticas por grupos de edad
        age_groups = {"0-2 años": 0, "2-5 años": 0, "5-12 años": 0, "12+ años": 0}
        
        # Estadísticas por estado nutricional
        nutritional_status = {}
        
        # Diagnósticos con IA
        with_ai = 0

        for diagnostic in diagnostics:
            # Por sexo
            if diagnostic.sexo == 'H':
                gender_stats["masculino"] += 1
            else:
                gender_stats["femenino"] += 1
            
            # Por grupos de edad
            edad = diagnostic.edad_anos
            if edad < 2:
                age_groups["0-2 años"] += 1
            elif edad < 5:
                age_groups["2-5 años"] += 1
            elif edad < 12:
                age_groups["5-12 años"] += 1
            else:
                age_groups["12+ años"] += 1
            
            # Por estado nutricional (usando valoración IMC/Talla)
            imc_status = diagnostic.valoracion_imc_talla
            if imc_status in nutritional_status:
                nutritional_status[imc_status] += 1
            else:
                nutritional_status[imc_status] = 1
            
            # Con IA
            if diagnostic.ai_recommendations:
                with_ai += 1

        return jsonify({
            "message": "Estadísticas obtenidas exitosamente.",
            "stats": {
                "total_diagnostics": total_diagnostics,
                "by_gender": gender_stats,
                "by_age_group": age_groups,
                "by_nutritional_status": nutritional_status,
                "with_ai_recommendations": with_ai,
                "ai_coverage_percentage": round((with_ai / total_diagnostics) * 100, 2)
            }
        }), 200

    except Exception as e:
        return jsonify({"message": f"Error al obtener estadísticas: {str(e)}"}), 500

# --- RUTA DE PRUEBA PARA GEMINI AI ---
@app.route('/test-ai', methods=['GET'])
@token_required
def test_ai(current_user_id):
    """
    Endpoint para probar la conexión con Gemini AI
    """
    try:
        if not model:
            return jsonify({
                "message": "Error: Modelo de IA no está disponible",
                "status": "error"
            }), 500

        # Prompt simple de prueba
        test_prompt = "Responde con un JSON simple que contenga: {'status': 'ok', 'message': 'Gemini AI funcionando correctamente'}"
        
        response = model.generate_content(test_prompt)
        
        if response and response.text:
            return jsonify({
                "message": "Gemini AI está funcionando correctamente",
                "status": "success",
                "response": response.text[:200]  # Primeros 200 caracteres
            }), 200
        else:
            return jsonify({
                "message": "Error: No se recibió respuesta de Gemini AI",
                "status": "error"
            }), 500

    except Exception as e:
        return jsonify({
            "message": f"Error al probar Gemini AI: {str(e)}",
            "status": "error"
        }), 500

if __name__ == '__main__':
    port = int(os.getenv("PORT", 5000))  # Render asigna el puerto dinámicamente
    app.run(host="0.0.0.0", port=port)
    